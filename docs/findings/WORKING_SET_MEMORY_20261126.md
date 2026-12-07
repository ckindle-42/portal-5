# Working-set memory: security-reviewer + hunt-reasoning (2026-11-26, measured 2026-12-06)

Read-only lane: live stack logs, `/api/ps`, oMLX `/v1/models/status` + `/admin/api/models`,
`POST /admin/seat-fit`, and host `ps`/`vm_stat`. No model was loaded or unloaded; no service
was restarted. Every live number below carries the snapshot it came from — the oMLX ceiling
moves with host free memory (P5-OMLX-CEILING-001), so a number without a moment is not a
measurement.

**Status of the brief's incident at HEAD:** the specific seats have changed (the reviewer is
`Qwen4-35B-A3B-oQ4e-mtp`, not Inkling; job-waits-active-seat has landed as `2567e77dc`), but
the co-fit failure is **not** obsolete: the declared `security-hunt` set still does not fit
(§1). This lane adds the enforcement that was missing (§5).

## 1 — How the guard projects memory

Formulas are from `portal/platform/inference/load_guard.py` at `c4363236b921`.

### Ollama

```text
_estimate_ollama_need(weights, show, model):
    kv = _ollama_kv_bytes(geometry, context_tokens(model))   # baked num_ctx or -ctxNk tag
    projected = weights + kv            # when geometry is complete
              | weights * LOAD_GUARD_FACTOR                  # fallback, factor default 1.25
need = max(projected, observed_resident)                      # observed can raise it
```

`workspace.context_limit` is **not** read. The context that enters the KV term is the tag's
baked `num_ctx` (`_context_tokens`), which a derived `-ctxNk` tag or `/api/show` metadata
supplies. Lowering only `config/portal.yaml` `context_limit` does not change this projection.

### oMLX

```text
omlx_projected = offload_resident_share        # when <family>_ssd_offload is on in
                                               # /admin/api/models settings and the engine
                                               # reports <family>_resident_bytes/_mmap_bytes
                 else estimated_size           # /v1/models/status, cold checkpoint estimate
```

There is **no** context term: the engine's own `estimated_size` (weights + its KV at the
checkpoint's configured window) is taken as-is (`_omlx_projected_bytes`). A workspace
`context_limit: 262144` therefore does **not** inflate the guard's oMLX projection — the
projection is whatever the engine reports for that checkpoint (and, with SSD offload on, the
resident share the engine reports).

### Budgets

| Purpose | Formula | Live sample |
| --- | --- | --- |
| oMLX cold admission headroom | `final_ceiling * OMLX_PREFILL_SAFE_ZONE − loaded − LOAD_GUARD_MARGIN_GB` | zone `0.8`, margin `2.0` GiB (container env) |
| Working-set budget (`seat_fit._working_set_budget_gib`, any oMLX member) | `final_ceiling * zone − margin` | `32.58 × 0.8 − 2.0 = 24.07` GiB |
| Working-set budget (no oMLO member) | `available_gib` (headroom after idle reclaim, less margin) | n/a for `security-hunt` |
| Single-seat `over_budget` | `projected > available_gib` | live snapshot |
| `never_fit` | only against a fixed `LOAD_GUARD_CEILING_GB` | not asserted here (`LOAD_GUARD_CEILING_GB=0`) |

`final_ceiling` is oMLX's live figure; the balanced memory-guard tier derives it from host
free/inactive memory. Observed over ~10 minutes on 2026-12-06: **34.13 → 32.58 → 28.34 →
25.08 GiB**. Any single fit verdict is a snapshot, not a property of the pair.

### The pair, live (2026-12-06, one `POST /admin/seat-fit` snapshot)

Snapshot: `ceiling_gib=32.58`, `margin_gib=2.0`, `omlx_prefill_zone=0.8`,
`available_gib=30.58`, `working_set budget_gib=24.07`.

| Seat | model hint | engine | projected (GiB) | source |
| --- | --- | --- | ---: | --- |
| `security-reviewer` | `Qwen4-35B-A3B-oQ4e-mtp` | oMLX | **21.92** | PLE SSD-offload resident share (`qwen4_ple_ssd_offload: true`, `qwen4_ple_mmap_bytes=23535950307`); full `estimated_size` is 34.44 GiB |
| `hunt-reasoning` | `gemma4:26b-a4b-it-qat-ctx8k-hunt` → `gemma-4-26b-a4b-it-QAT-4bit` | oMLX | **15.26** | `estimated_size=16389280502` (no SSD-offload setting) |
| set `security-hunt` | both, deduplicated | oMLX | **37.18** | 21.92 + 15.26 |
| set budget | | | **24.07** | 32.58 × 0.8 − 2.0 |
| **shortfall** | | | **13.11 GiB** | 37.18 − 24.07 |

`fits: false` for the set. At the highest ceiling sampled the same minute (34.13 GiB) the
budget is 25.30 GiB — still ~11.9 GiB short. `over_budget_working_sets` in the same report is
**empty** because `security-hunt` is declared `mode: yield`, and only `co_resident` rows are
listed there (see §5).

The brief's incident numbers (Inkling 16.5 + gemma 15.3 = 31.8 vs 13.2 headroom, 2.1 short)
are consistent with the same formulas under the 2026-11-26 seats: Inkling's oMLX estimate is
still `17689868022` B = 16.47 GiB, gemma QAT 15.26 GiB, and a 0.8-zone budget off a ~36.7
decimal-GB ceiling is ~27.4 GiB — 31.8 does not clear it either. The seats changed; the
arithmetic did not.

Live load-guard receipts (`docker logs portal5-pipeline | grep load_guard`), this host:

```text
load_guard: active memory handoff prefill_zone=0.8 reclaim_ratio=0.25 margin_gib=2.0 omlx_settle_s=12
load_guard: cold load admitted engine=omlx model=VulnLLM-R-7B-4bit need_gib=4.2 headroom_gib=29.1 waited_s=0.3
load_guard: cold load admitted engine=ollama model=hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k need_gib=23.8 headroom_gib=27.9 waited_s=0.1
load_guard: Ollama dropped the resident router tag hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M-ctx2k; re-pinning it
```

No hunt-preflight refusal appears in the current log window (the container log is short);
the co-fit failure above is from the seat-fit report, not from a fresh refusal line.

## 2 — Where the ~37 GiB host budget goes

Host: **64.0 GiB** unified (`hw.memsize`). oMLX `final_ceiling` under the balanced tier is
the model-memory budget the guard uses; it is **not** a partition of the host — it moves with
free/inactive memory and excludes whatever other processes already hold.

| Component | How it enters the budget | Live reading (2026-12-06) |
| --- | --- | --- |
| oMLX `final_ceiling` | the guard's whole model budget when `LOAD_GUARD_CEILING_GB=0` | 25.1–34.1 GiB across samples |
| Prefill safe zone | `OMLX_PREFILL_SAFE_ZONE_RATIO=0.8` — only 80 % of the ceiling is usable while a seat must still prefill | 0.8 (container env) |
| Margin | `LOAD_GUARD_MARGIN_GB=2` subtracted from every admission budget | 2.0 GiB |
| Pinned router model | Ollama resident, `hold: pinned`, never evicted | `gemma-4-E4B…-ctx2k` **0.17 GiB** (`/api/ps`) |
| oMLX residents at sample | `current_model_memory` | 0 GiB (first sample) → `VulnLLM-R-7B-4bit` 4.2 GiB loaded later |
| Idle Ollama | reclaimable, counted as available | 0 GiB extra at seat-fit time (router pinned only) |
| Host MLX services | outside oMLX's ceiling; consume the same unified pool | `:8918` 0.03, `:8924` 0.03, `:8942` 0.03, `:8946` **0.18** GiB RSS |
| MFLUX `:8933` / ACE-Step `:8912` / video `:8935` | host jobs, outside the ceiling | 0.03 / 0.03 / 0.02 GiB RSS (idle, not generating) |
| oMLX server itself | process, not a model | 0.06 GiB RSS |
| Ollama server + router weights | Ollama side of the pool | ~2.8 GiB RSS (`llama-server`) |
| Docker VM | separate allocation; images 65 GB on disk, VM RSS small when idle | `com.docker.virtualization` ~0.01 GiB RSS at sample |

Sample `vm_stat` (16 kB pages): free 1.75 GiB, active 22.0 GiB, inactive 22.0 GiB, wired
6.4 GiB. The ceiling tracks free+inactive reclaimable by oMLX's tier, not this total.

**Takeaway:** the brief's "36.7 GiB budget with only the router pinned" is the live
`final_ceiling` (~36.65 decimal GB ≈ 34.1 GiB) at a quiet moment. The number a working set
must clear is smaller still: `ceiling × 0.8 − 2.0` ≈ **24–27 GiB** for an all-oMLX set.
37.2 GiB of set projection cannot enter a 24–27 GiB door regardless of which chat seat is
declared.

## 3 — Chat-workspace → background-job pairs (`config/portal.yaml` at HEAD)

Sizes are the live seat-fit / oMLX projections from §1 where the seat is served; "co-fit"
compares the pair's deduplicated projection to the working-set budget (24.07 GiB at the
snapshot). Model hints are config, not measurements.

| Chat / driver seat | Background work | Models involved | Set projection | Co-fit today? |
| --- | --- | --- | ---: | --- |
| `security-reviewer` (`Qwen4-35B-A3B-oQ4e-mtp`, 21.92) | hunt via `investigation_start` → `hunt-reasoning` | reviewer 21.92 + hunt `gemma-4-26b-a4b-it-QAT-4bit` 15.26 | **37.18** | **No** (budget 24.07; declared `security-hunt`, mode `yield`) |
| `security-reviewer` | review_* (deterministic reader; no second Pipeline seat) | reviewer only | 21.92 | Yes (single seat) |
| `security-reviewer` / `security-investigator` (same Qwen4 hint) | investigation query path | same checkpoint, deduplicated | 21.92 | Yes (one resident model) |
| hunt judge (`PORTAL_HUNT_JUDGE_*`) | not configured in live env | — | — | n/a — no judge seat |
| hunt embedding (`PORTAL_HUNT_EMBEDDING_*`) | not configured; platform embedder `:8946` when used | host embedder, not a Pipeline seat | — | n/a |
| `auto-council` (`gemma-4-26b-a4b-it-QAT-4bit`, 15.26) | council role calls, same checkpoint as hunt | shares hunt's model | 0 extra if hunt resident | Shares one model; not in a declared set |
| `auto-compliance` / `compliance-mapping::qwen38` | compliance interactive work | both resolve `Qwen3.8-27B-oQ4e-mtp` 16.60 | **16.60** | **Yes** (declared `compliance-interactive`, mode `co_resident`, budget 24.07) |
| compliance council seats (`compliance-council-*`, `compliance-reading-overflow`) | assessment/council rosters, caller-supplied | Qwen3.8 27B / Granite 4.1 30B / DeepSeek-R1 8B / gemma 26b | per roster | No fixed pair declared; eval module off (`modules.eval.enabled: false`) |
| `auto-research` (`Nex-N2-mini…ctx32k`) | deep research runs in-process on the chat model | one Ollama seat | per hint | No second Pipeline seat |
| `auto-vision` (`qwen3-vl:32b-ctx16k`) | `image_start` → MFLUX `:8933` (host) | chat seat + host image job | host job, not a Pipeline set | Outside load-guard set accounting |
| `auto-audio` / `::image` `::video` `::music` | transcribe / video-mlx `:8935` / ACE-Step `:8912` (host) | chat seat + host jobs | host jobs | Outside load-guard set accounting |
| media generation peaks (config estimates, not guard projections) | MFLUX 18 GB, ACE-Step ~16 GB, MiniMax Music3 ~22 GB, LTX-2.5 18–25 GB | host-native | — | Separate from the 24 GiB oMLX set budget; concurrent host fit is an operator question |

Only two working sets are declared today (`working_sets:` in `config/portal.yaml`):
`compliance-interactive` (co_resident) and `security-hunt` (yield).

## 4 — Options to make security-reviewer + hunt-reasoning co-fit

Numbers from the §1 snapshot (budget 24.07 GiB; shortfall 13.11 GiB). Seat changes are the
orchestrator's call; nothing below was applied.

### Option 1 — Shrink the reviewer's projection (context trim or a smaller checkpoint)

- **Trimming `context_limit` in `portal.yaml` alone closes 0 GiB.** The guard never reads it
  for oMLX; the projection is the engine's `estimated_size` / offload resident share. This is
  a code fact (`_omlx_projected_bytes`), not a hypothesis.
- Trimming the **engine-side** window (`settings.max_context_window`, currently 262144) might
  shrink `estimated_size` if the engine sizes KV from it — unproven here; would need a fresh
  `/v1/models/status` after an operator-applied change. Not measurable from this lane without
  touching seat settings.
- **Reviewer's real need:** `max_tool_hops: 8`, `predict_limit: 32768`. Eight hops bound the
  *number* of tool calls, not their token weight; no live review trace was read here, so no
  honest minimum window can be derived. A 64 k window would be a guess, and even a large KV
  cut is unlikely to free 13 GiB — the bulk is weights (PLE mmap 21.9 GiB).
- **Smaller reviewer checkpoint** (e.g. granite 8B ≈ single-digit GiB) would close the gap
  with room to spare, but the brief's own history says granite never calls
  `investigation_start` (`7581710da`), so that is a capability regression, not a fit.

### Option 2 — Run hunt-reasoning on the already-loaded reviewer model

- Deduplicated projection = **21.92 GiB ≤ 24.07 GiB** — fits with 2.15 GiB to spare.
- Mechanically the cheapest: one resident model, zero co-residency pressure, and the declared
  set becomes trivially satisfiable.
- **Evidence gap:** no A/B shows `Qwen4-35B-A3B-oQ4e-mtp` matching the QAT gemma's structured
  hunt outputs (the hunt parses JSON answers; `hunt-reasoning` pins temperature 0.0 for that
  reason). Until such evidence exists this is an unproven seat change → orchestrator.

### Option 3 — Smaller hunt-reasoning model

- Must project ≤ 24.07 − 21.92 = **2.15 GiB** while the reviewer is resident — smaller than
  any 26B-class reasoner; only a ≤2 B-class model clears that, which is unlikely to hold hunt
  judgement quality.
- If the reviewer is *not* resident (serialized by yield), the hunt alone has the whole
  24.07 GiB budget and today's 15.26 GiB gemma fits — but that is the thrash regime the brief
  forbids, not co-residency.

### Option 4 — Raise the budget (host / ceiling)

- Budget is `ceiling × 0.8 − 2.0`. To fit 37.18 GiB the ceiling must be ≥ **48.98 GiB**
  (37.18 + 2.0) / 0.8 — above the host's quiet-host ceiling observed here (≤34.1 GiB) and
  close to physical total (64 GiB) before Docker, services and the OS. Not available under
  the current balanced tier; a custom tier / fixed `LOAD_GUARD_CEILING_GB` changes the
  accounting but cannot create bytes the host does not have.
- Raising `OMLX_PREFILL_SAFE_ZONE_RATIO` toward 1.0 would admit more at once but removes the
  prefill reserve the engine needs to stay alive (2026-11-20 prefill abort incident) — not
  recommended.

### Option 5 — SSD-offload / resident-share tuning on the reviewer

- The 21.92 GiB figure is already the PLE mmap resident share (`qwen4_ple_resident_bytes` is
  the full 34.44 GiB; mmap is 21.92). Further offload tuning is an oMLX operator setting
  outside this repo and was not measured.

### Recommendation (evidence-weighted)

1. **Keep the declaration and make it honest:** `security-hunt` stays a declared set; the
   preflight must report `fits: false` for it (Deliverable B) instead of silence under
   `mode: yield`.
2. **Preferred path to co-residency, pending orchestrator seat call:** Option 2 (hunt on the
   reviewer's resident model) *if* a live A/B shows parity — it is the only option that fits
   today's numbers without new hardware or a capability-lost seat. Until that A/B exists,
   **do not change seats**; carry the pair as `yield` (job waits, no thrash — Deliverable B)
   and treat the 13.11 GiB shortfall as a measured open item.
3. Options 1 (portal context trim), 3 (tiny hunt model) and 4 (ceiling) do not close the gap
   under the current formulas or cost a capability; they are recorded so they are not
   re-proposed without new numbers.

## 5 — What this lane enforces (and what it does not)

| Brief Deliverable B item | State after `8de5e1e6e` |
| --- | --- |
| Config declaration, schema-validated | **Present.** `working_sets:` in `config/portal.yaml`; `WorkingSetSpec` in `config.py`; structural validation in `config_validate.py`; unknown-workspace check in the `PortalConfig` validator. |
| Seed `security-reviewer` + `hunt-reasoning` | **Present** (`security-hunt`). Judge/embedding are not Pipeline seats (env unset; embedder is host `:8946`) — correctly absent. |
| sync-config / validate-system fails or WARNs when a set's projected memory exceeds the budget | **Implemented** (`scripts/validation/config.py` check `co_resident_fit`, order K). Uses live `POST /admin/seat-fit` (the guard's formula). FAIL when a `co_resident` set is over budget; WARN when a `yield` set is over budget (it is declared to serialize) or the probe is offline. Receipt on this host: `FAIL co-resident sets over budget: compliance-interactive` with `security-hunt projected=37.18 fits=False` at a depressed live budget (~9.6 GiB while the ceiling was squeezed). |
| Runtime no-thrash: while a set job is in flight, do not evict its partner seats | **Implemented.** `LoadGuard.begin_co_resident_work` holds shared activity locks on every resolved model of the set; `POST /admin/co-resident-lease` streams them for the life of the hunt job (`product_jobs._co_resident_job_lease`, acquired after preflight). Existing `busy`/`_active_elsewhere` checks then keep any load from evicting a partner. Stall-based: locks drop when the stream closes. A missing/failed lease logs and the hunt continues (rollout-safe). |
| Unit tests for validation and no-thrash | Superseded by the 2026-12-06 revision: **no new tests**; test lines did not rise (gate `test_lines=113581 ≤ 113869`). |

An unmerged lane branch `lane/working-set-coresidency` (`1825239ec`, 2026-11-26) contains an
earlier cut of the missing pieces (lease endpoint, guard exclusions, a `co_resident_fit`
validate-system check, and a draft of this file). It is 297 commits behind HEAD, built on a
different config key (`co_resident_sets:` list), and this lane re-implemented against today's
`working_sets` schema rather than merging it. It remains design input only.

## 6 — Reproducing the measurements

```bash
# Live seat-fit + working-set rows (read-only; pure measurement per the handler docstring)
PKEY=$(grep -E '^PIPELINE_API_KEY=' /Users/chris/projects/portal-5/.env | cut -d= -f2-)
curl -fsS -X POST http://localhost:9099/admin/seat-fit \
  -H "Authorization: Bearer $PKEY" -H 'Content-Type: application/json' -d '{}' \
  | python3 -m json.tool | less   # look for .working_sets[], .ceiling_gib, .omlx_prefill_zone

# oMLX ceiling and checkpoint estimates
KEY=$(grep -E '^OMLX_API_KEY=' /Users/chris/projects/portal-5/.env | cut -d= -f2-)
curl -fsS -H "Authorization: Bearer $KEY" http://localhost:8085/v1/models/status

# Guard decisions in the live log
docker logs portal5-pipeline 2>&1 | grep load_guard

# validate-system check K (needs PIPELINE_API_KEY in the environment)
uv run python -c 'from scripts.validation.config import check_co_resident_fit as c; print(c()[:2])'
```

Expected: a `security-hunt` row with `projected_gib ≈ 37.2`, `budget_gib` moving with the
ceiling (24–27 GiB on a quiet host; lower under pressure), `fits: false` while the shortfall
stands. A `fits: true` with `projected_gib` still ~37 would mean the budget formula changed —
re-read `_working_set_budget_gib`. Check K should WARN on a `yield` overage alone and FAIL as
soon as any `co_resident` set (e.g. `compliance-interactive`) is also over.
