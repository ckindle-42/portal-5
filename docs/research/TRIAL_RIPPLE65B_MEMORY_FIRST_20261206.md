# Trial: Ripple-65B Preview Q4_K_M — memory-first look, then a short-context coding A/B

Date: 2026-12-06 · Lane: `lane/gen-research-shortlist-portal-5-4b5d9428` ·
Seed: `docs/research/LANDSCAPE_20261205.md` shortlist item 4.

**Status: the trial has not run.** No weights are local (verified on both stores below). This note
records the named seat decision, the required code walk, the measured host/config numbers, the fit
math, and the exact live commands. A vendor number is never the verdict; the receipt sections are
empty until the live run fills them. Nothing here changes a seat, a model entry, routing or effort.

## The named seat decision (MODEL_SEAT_PROCESS rule 1)

- **Seats in question:** `auto-coding::laguna` first; `auto-coding` only if memory holds.
- **Incumbents:** `auto-coding::laguna` → `portal5/laguna-xs21:q4_K_M-ctx128k` (Laguna-XS-2.1-4bit on
  oMLX, ctx 131072, keep_alive 15m, 29/42 on the laguna-seat WFE, coding 9/9). `auto-coding` →
  `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` (ctx 98304, think on; seated 2026-11-01, 15/16 vs
  Qwen3-Coder 5/16), oMLX-served as `Qwen3.8-27B-oQ4e-mtp` via alias, GGUF twin registered as fallback.
- **Candidate:** Ricursive Ripple-65B Preview, GGUF `Q4_K_M` (dense 65B, 80 layers, hybrid SWA).
- **Action if the candidate wins:** a 2–3 day real-use trial in the laguna variant (rule 7), one
  config edit; `auto-coding` moves only if the memory gate passed.
- **Budget:** the memory gate is one pull + two admin calls; the A/B is one WFE coding suite per arm
  on a quiet host, incumbent arms first.
- **Default if unproven:** keep both incumbents (rule 9).
- **Failure criteria (from the seed):** it does not load under the memory guard, or quality does not
  beat Laguna on the same instrument. Vendor Terminal-Bench 80.5 is not the instrument.

## Code walk (pipeline first, then the module)

- **Memory/load guard** — `portal/platform/inference/load_guard.py`. Every engine load is admitted by
  one host-wide gate; `plan()` (lines ~3287–3360, route `POST /admin/load-plan`,
  `portal/platform/inference/router/handlers.py:601`, `app.py:57`) answers "would these models fit
  together right now" with `need_gib` / `available_gib` / `fits`, pure measurement. Ollama need =
  weights + KV at the baked `num_ctx` (`_estimate_ollama_need`, `_ollama_kv_bytes`; per-layer
  geometry from `/api/show`, sliding layers capped at the window, cache bytes from
  `OLLAMA_KV_CACHE_TYPE`, default `q8_0`); unsizable geometry falls back to weights ×
  `LOAD_GUARD_FACTOR` (1.25). oMLX cold loads are admitted only inside the engine's prefill-safe
  share (`_omlx_available`: `ceiling × prefill_safe_zone_ratio − used − margin`); an Ollama load must
  also leave the resident oMLX seat its prefill share (`_omlx_ollama_load_cap`). Margin 2 GiB
  (`LOAD_GUARD_MARGIN_GB`); no fixed ceiling set (`LOAD_GUARD_CEILING_GB` unset → balanced tier's
  live ceiling).
- **Handoff** — `scripts/lib/util.sh:393-401` exports `OMLX_PREFILL_SAFE_ZONE_RATIO` and
  `OMLX_MEMORY_GUARD_TIER` from the engine settings; bypassing it leaves the guard blind (CLAUDE.md
  rule 15). Fact unit: `unit-ADMIN_GUIDE-load-guard-model-memory`.
- **Routing/fallback** — `portal/platform/inference/cluster_backends.py:490`
  (`get_backend_candidates`: workspace groups in priority order, then fallback group, then any
  healthy backend); hint resolution per backend (`resolve_model`, `cluster_backends.py:211`) with
  alias translation from `config/backends.yaml` `omlx-coding` / `ollama-coding`.
- **Module concerned (coding seats)** — `config/backends.yaml`: group `coding` → `omlx-coding`
  (priority 10) declares `Laguna-XS-2.1-4bit`, `Qwen3.8-27B-oQ4e-mtp` (+ `:opencode`/`:pi` LoRA
  profiles), `Qwen3.8-27B-4bit` (DFlash2); `ollama-coding` holds the GGUF twins
  (`portal5/laguna-xs21:q4_K_M-ctx128k`, `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M[-ctx32k|-ctx96k]`).
  `config/portal.yaml` pins the workspace hints quoted above.
- **Instruments** — `tests/wfe/runner.py` (fitness runner; `--model <tag>` goes out as production's
  `?model=`), `tests/wfe/campaign.py` (arm-at-a-time driver, debug JSONL, offline rescore),
  `scripts/bench_seat_ab.py` (trace-verified A/B; suites research/vision/council/reading/uncensored —
  no coding suite), `scripts/seat_preflight.py` + `scripts/host_quiet.py` (host-quiet start gate).
- **What this trial changes: nothing.** Steps 0–2 are a download plus two admin calls; the A/B
  (step 3) is read-only against seats. The only file the trial would ever touch is
  `config/backends.yaml` (see finding 3) — an operator edit, out of this lane's scope.

## Measured before (real numbers, sources named)

Host (measured 2026-12-06, this Mac, `sysctl`/`vm_stat`/`df`): physical 68,719,476,736 B = **64 GiB**
(M4 Pro, Mac16,11). At note-time: pages free 5,733 (0.09 GiB), inactive 848,685 (12.95 GiB), active
849,740 (12.96 GiB), wired 1,948,790 (29.74 GiB); swap 2 GB total, 1.15 GB used. Ollama model volume
`~/.ollama/models` (system disk, 310 GiB free) per `scripts/lib/util.sh:999`; `/Volumes/data01` has
135 GiB free at 93%.

Guard handoff (read from `~/.omlx/settings.json` `memory` block, the values `launch.sh up` exports):
`prefill_safe_zone_ratio: 0.8`, `memory_guard_tier: balanced` → reclaim 0.25, custom ceiling 0.0,
soft 0.85 / hard 0.95. Known behaviour: the balanced ceiling follows host free memory — observed live
range 18–42 GiB, static max 58.88 GiB (`KNOWN_LIMITATIONS.md` "oMLX balanced memory-guard ceiling
moves with free memory", 2026-10-22).

Weights (Hub API `…/tree/main`, checked 2026-12-06; second source: the seed's card numbers, agreeing
in every quant): `Ripple-65B-Preview.Q4_K_M.gguf` = 38,798,821,120 B = **36.13 GiB** (the seed's
"38.8 GB" is decimal-GB); Q3_K_L 31.26 GiB; Q5_K_M 42.61 GiB; Q8_0 64.11 GiB; BF16 120.67 GiB. MLX
4-bit conversion `frogggias/Ripple-65B-Preview-MLX-4bit` totals **33.95 GiB** (17 files; matches the
seed's secondary-roundup "36.4 GB" decimal) — with a separate `Ripple-65B-MLX-repair-patches` repo
layered on it, i.e. the base conversion needed repairs. A DFlash2 draft ships beside it
(`ricursiveAI/Ripple-65B-Preview-DFlash2`).

Geometry (`ricursiveAI/Ripple-65B-Preview` `config.json`, fetched 2026-12-06): `num_hidden_layers`
80, `num_attention_heads` 80, `num_key_value_heads` 8, `head_dim` 128, `is_hybrid_swa: true`,
`sliding_window: 1024`, layer types = 64 sliding + 16 full (4:1 pattern), `max_position_embeddings`
2,097,152. GGUF metadata (`…/api/models/prithivMLmods/Ripple-65B-Preview-GGUF`): `architecture:
"ricursive"`, `context_length: 2097152`, 64.78B params. **No Ripple weights are local**: `ollama
list | grep -ci ripple` → 0; `ls /Volumes/data01/omlx-models | grep -ci ripple` → 0.

KV math (computed from the geometry and the guard's own sizing, `q8_0` = 1.0625 B/elem):

| Case | Per full-attn token | Sliding (flat) | ctx 8k | ctx 32k | ctx 128k |
| --- | --- | --- | --- | --- | --- |
| A: runner honors hybrid SWA | 16×8×128×2×1.0625 = 34,816 B ≈ 34.0 KiB | 64×2,176×1024 ≈ 0.13 GiB | ≈ 0.40 GiB | ≈ 1.20 GiB | ≈ 4.38 GiB |
| B: runner sizes all 80 layers at ctx | 174,080 B ≈ 170 KiB | — | ≈ 1.60 GiB | ≈ 5.31 GiB | ≈ 21.2 GiB |

At f16 cache, double the byte rates. Case A vs B is decided live by the served tag's geometry
(`ollama show … --modelfile` — every FROM/parameter line) and by observed residency.

Fit against the guard (need ≤ ceiling − oMLX used − 2 GiB margin, all residents evictable):

| Path | Need (ctx 32k) | Admitted iff live ceiling ≥ | Precedent check |
| --- | --- | --- | --- |
| GGUF Q4_K_M, case A | 36.13 + 1.20 = **37.33 GiB** | ≈ 39.3 GiB | top of the observed 18–42 GiB range — possible only quiet |
| GGUF Q4_K_M, case B | 36.13 + 5.31 = **41.44 GiB** | ≈ 43.4 GiB | above every observed live ceiling → refused |
| Unsizable geometry (guard fallback ×1.25) | **45.16 GiB** | ≈ 47.2 GiB | refused (by design) |
| MLX 4-bit via oMLX (prefill-safe zone 0.8) | ≈ 34 GiB | ≈ 45.5 GiB | the engine-parity path costs ~6 GiB more ceiling than GGUF case A |

Context is mandatory to cap: at 128k in case B the KV alone (21.2 GiB) puts the load past the
physical budget; at the arch's 2M ceiling it is ~166 GiB, i.e. impossible. This matches the seed's
"KV for a long agent session on a dense 65B does not fit unless the trial caps context". The 2026-09
WFE precedent in `tests/wfe/workloads.yaml` is the warning shape: a 76.1 GiB-resident arm measured
41.5 GB of swap and was excluded rather than measured ("running its 39 rows would measure paging,
not the model"). Incumbent sizes for co-residency: the incumbent GGUF twins are ~17 GB (Qwen3.8) and
~20 GB (Laguna) tag size; while either seat is resident on oMLX, a 36+ GiB Ollama load must evict it
(the guard does that itself) — arms run serially.

## Findings that gate the trial

1. **`plan()` measures only what the engines can see.** `_omlx_entry` matches ids in
   `/v1/models/status` and `_need()` needs the tag in `/api/tags`; an unpulled tag reports
   `adds_gib: 0, fits: true` — a vacuous pass. And a tag with no baked `num_ctx` and no `-ctxNk`
   suffix hits the ×1.25 fallback (45.16 GiB), not real KV. So the gate must run **after** the pull
   and against a **derived `-ctxNk` tag** with `num_ctx` baked (0 extra bytes, shares the base
   weights blob).
2. **Engine support for `ricursive` is a live gate, not a given.** llama.cpp architecture support
   landed as PR #31692 (community note, 2026-11-18); Ollama 0.40.21 (installed here) bumped llama.cpp
   to b12973 on 2026-12-04 — whether that build carries it is shown by the first load attempt. oMLX
   0.8.5 support for the checkpoint is unknown (Qwen4 needed 0.8.5). An engine error on load is the
   trial's first verdict, not a failure of method.
3. **The product-served A/B needs one operator-approved config edit.** The WFE runner sends its arm
   as production's `?model=`, and `preinject._resolve_model_override` accepts only ids declared in
   `config/backends.yaml` (`_known_backend_models`: group model ids — aliases alone do not qualify);
   an unregistered tag is a **silent no-op** that serves the workspace's own hint, i.e. fake rows
   (the gpt-oss 0.000 artifact class). Unregistered hints that reach the streaming resolver fall back
   to the backend's first model with only a warning (`streaming.py:3215-3243`). The memory gate needs
   no config edit; the A/B cannot start until the operator declares the derived tag (a bench lane in
   `config/bench_workspaces.yaml` + the id in a backends group, per CLAUDE.md rule 6). Until then the
   challenger can only be screened single-turn through the native passthrough — a screening
   instrument, not the coding-agent instrument.
4. **Short context must be baked into the arm tag.** The derived tag's baked `num_ctx` is what the
   guard sizes KV from; a 2M-context tag invites a cache the host cannot hold (finding 1's fallback
   would also refuse it — correctly).

## Live receipt (orchestrator runs; empty below)

```bash
# Step 0 — acquire + pin context (Ollama path; the path whose bytes are verified today)
ollama pull hf.co/prithivMLmods/Ripple-65B-Preview-GGUF:Q4_K_M          # 36.13 GiB → ~/.ollama/models
printf 'FROM hf.co/prithivMLmods/Ripple-65B-Preview-GGUF:Q4_K_M\nPARAMETER num_ctx 32768\n' \
  > /tmp/ripple65b-q4km-ctx32k.Modelfile
ollama create ripple65b:Q4_K_M-ctx32k -f /tmp/ripple65b-q4km-ctx32k.Modelfile
ollama show ripple65b:Q4_K_M-ctx32k --modelfile     # read the sliding-window/key-length lines → case A or B

# Step 1 — memory gate, pure measurement (pipeline :9099, regular API key)
curl -s -X POST http://localhost:9099/admin/load-plan \
  -H "Authorization: Bearer $PIPELINE_API_KEY" -H 'Content-Type: application/json' \
  -d '{"models":[{"engine":"ollama","model":"ripple65b:Q4_K_M-ctx32k"}]}' | python3 -m json.tool

# Step 2 — the load attempt IS the receipt (load-guarded native route, no config edit)
curl -s -X POST http://localhost:9099/ollama/api/chat \
  -H "Authorization: Bearer $PIPELINE_API_KEY" -H 'Content-Type: application/json' \
  -d '{"model":"ripple65b:Q4_K_M-ctx32k","stream":false,"options":{"num_predict":64}, \
       "messages":[{"role":"user","content":"Reply with the single word: ok"}]}'
# Admitted → HTTP 200 with real generation; refused → HTTP 507 "would exceed" (reason projected-exceeds).
# Run on a quiet host (scripts/host_quiet.py discipline); watch the guard's log lines and
# portal5_load_guard_headroom_bytes / _ceiling_bytes at the decision.

# Step 3 — ONLY if steps 1–2 pass: operator declares the tag, then the same instrument per arm
uv run python -m tests.wfe.campaign --plan tests/wfe/workloads.yaml \
  --campaign-id ripple65b-ab-<date> --workspace auto-coding --suite coding_production \
  --arm <arm-tag> --repeat 3     # arms: incumbent laguna, incumbent qwen3.8-ctx96k, challenger, one per process
# then offline rescore + independent judges (tests/wfe/report.py, judge_council) per rule 8.
```

What shows it worked / did not:

| Receipt | Pass shape | Fail shape |
| --- | --- | --- |
| Step 1 plan | `fits: true`, `need_gib` ≈ 37.3 ± KV-case delta, `available_gib` ≥ need | `fits: false` with `need_gib` ≈ 45.2 (unsizable fallback) or `available_gib` < need |
| Step 2 load | 200 + `load_guard: admitted …` log; token/s on this host | 507 `projected-exceeds`, or an engine `ricursive`-unsupported error, or a mid-prefill abort |
| Step 3 A/B | challenger ≥ incumbent on the same suite/repeats, judges concur | challenger < incumbent → "unproven — keep the incumbent" (rule 9) |

- Step 0 receipt: *(empty — not run)*
- Step 1 receipt: *(empty — not run)*
- Step 2 receipt: *(empty — not run)*
- Step 3 receipt: *(empty — not run)*

## Sources

- `docs/research/LANDSCAPE_20261205.md` (shortlist item 4, seed; its numbers are vendor claims).
- Hub API 2026-12-06: `ricursiveAI/Ripple-65B-Preview` (config.json), `prithivMLmods/Ripple-65B-Preview-GGUF`
  (tree + gguf metadata), `frogggias/Ripple-65B-Preview-MLX-4bit` (tree).
- Measured on this host 2026-12-06: `sysctl hw.memsize`, `vm_stat`, `sysctl vm.swapusage`, `df`,
  `~/.omlx/settings.json`, `ollama list`, `ls /Volumes/data01/omlx-models`.
- Code anchors: `portal/platform/inference/load_guard.py`, `…/router/handlers.py`,
  `…/router/seat_fit.py`, `…/router/preinject.py`, `…/router/streaming.py`, `…/router/ollama_passthrough.py`,
  `…/cluster_backends.py`, `scripts/lib/util.sh`, `tests/wfe/runner.py`, `tests/wfe/campaign.py`,
  `tests/wfe/workloads.yaml`, `config/backends.yaml`, `config/portal.yaml`.
- Wiki fact-units: `unit-ADMIN_GUIDE-load-guard-model-memory`,
  `unit-mcp-dev-tooling-auto-coding-workspace-laguna-variant`,
  `unit-known-limitations-load-guard-omlx-swap`; `KNOWN_LIMITATIONS.md` (balanced-ceiling drift,
  `/api/ps` under-report, watchdog reset).
