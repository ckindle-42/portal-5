# Nemotron-Labs-Cascade-3-30B-A3B — research & evaluation scoping (2026-12-21)

Research-only lane. **Nothing here is applied**: no config, Modelfile, persona, route, seat, or
live-service change; no weights downloaded, loaded, or run. Every Portal claim carries a
`file:line` anchor on lane HEAD `33b26f4e87aff65780f75368daf4279f37a71baa`; every external claim
carries a dated primary source (all URLs fetched **2026-12-21** unless noted). Vendor benchmark
and speed figures are **publisher figures, not Portal results**. Per `docs/MODEL_SEAT_PROCESS.md`
Rule 1, a live run happens only for a named seat decision; this note supplies the decision
matrix and the handoff spec, and recommends **one** live evaluation first.

## Verdict summary

| Rank | Seat | Verdict | One-line reason |
|---|---|---|---|
| 1 | `auto-coding::laguna` | **worth live eval** | Agentic-coding upside is the model's design center (~1M agentic environments; SWE-V 75.7, TB2.1 85.3, NL2Repo 55.6 publisher); incumbent Laguna-XS-2.1 has a reproducible Portal instrument (29/42) to beat |
| 2 | `auto-daily` | **worth live eval, conditional on rank 1 passing its screen** | Same-family capability upgrade over Nemotron 3.5 Lightning at the same footprint class; cheap second A/B once the artifact is staged. Does **not** answer the open cold-start ledger row (that question is about smaller models) |
| 3 | `auto-coding` | **defer** | Publisher numbers are mixed vs Qwen3.8-27B on the one-shot job (LCB v6 84.2 vs 90.3, SWE Pro V1 59.4 vs 61.7); incumbent is measured 15/16 on Portal's own instrument and already DFlash2-accelerated |
| 4 | `auto-security` | **skip (no named gap)** | Incumbent Inkling-2-Mini measured 8/8 on the Portal QAT security bench; CyberGym 74.5 vs Qwen3.8's 73.6 is marginal; refusal behavior on authorized security work is unmeasured for Cascade |
| — | casefile seats (`security-reviewer`, `security-investigator`) | **skip (no named gap)** | Qwen4-35B-A3B matches or beats Cascade on the closest publisher benches (TB2.1 85.7 vs 85.3; DeepSWE 61.8 vs 55.4); direction filter keeps security casefile-led (`docs/research/LANDSCAPE_20261218.md:7`) |

**Recommended artifacts for the rank-1 eval** (details in §7):
- oMLX primary: `dsif2012/Nemotron-Labs-Cascade-3-30B-A3B-oQ4e` (17.59 GiB, imatrix-calibrated,
  8-bit-protected Mamba/attention/shared-expert mixers; publisher is a contributing oMLX developer).
- Ollama fallback: `bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF:Q4_K_M` (23.03 GiB, imatrix,
  quantized with llama.cpp b13560) + a derived `-ctx128k` Modelfile tag with
  `RENDERER nemotron-3-nano` / `PARSER nemotron-3-nano`.
- Optional speed arm, only after the plain arm passes: `MrKingLollipop/...-oQ4e-MTP` sidecar —
  real `mtp.*` tensors verified in its index, but trust caveats (§4, §5.4).
- **DFlash2 draft (`leventct/...-DFlash2`) is not usable on oMLX 0.8.7**: `nemotron_h` is absent
  from the engine's DFlash support list (verified in the installed engine source, §5.2).

**Stop-condition check (brief §Stop):** no hard blocker. Trustworthy MLX and GGUF quants exist
(bartowski, mlx-community, dsif2012); `nemotron_h` + `qwen3_coder` tool-format compatibility is
confirmed at source level on both engines (§5.2–5.3). What remains unproven is a live load and
live tool-loop on this host — that is the orchestrator's handoff (§7), not a reason to guess.

## 1. What was read live (read-only, 2026-12-21, ~20:00 UTC)

Quotes, per WORKER_CONTRACT §0. These are observations of the current system, not proof of any
candidate behavior.

```text
$ curl -sS http://127.0.0.1:11434/api/version
{"version":"0.40.25"}                      # moved past the 0.40.24 recorded in LANDSCAPE_20261218

$ curl -sS http://127.0.0.1:11434/api/tags   (filtered to nemotron)
hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k  23.7 GiB
hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M         23.7 GiB
# no Cascade tag present locally

$ curl -sS http://127.0.0.1:8085/v1/models/status
{"error":{"message":"API key required","type":"authentication_error",...}}   # oMLX up, key-gated

$ curl -sS http://127.0.0.1:9099/health
curl: (7) Failed to connect to 127.0.0.1 port 9099 ... Couldn't connect to server
# Pipeline was DOWN at read time — the orchestrator must bring the stack up before any setup proof

$ sysctl hw.memsize hw.model machdep.cpu.brand_string
hw.memsize: 68719476736        # 64 GiB unified memory
hw.model: Mac16,11
machdep.cpu.brand_string: Apple M4 Pro

$ ls ~/omlx-live/venv/lib/python3.13/site-packages/ | grep dist-info   (relevant)
omlx-0.8.7.dist-info
mlx_lm-0.32.3.dev8+g0d4d3d04f.dist-info
mlx-0.32.5.dist-info
xgrammar-0.2.9.dist-info
# mlx_lm/models/nemotron_h.py and mlx_lm/tool_parsers/qwen3_coder.py both present
# omlx/patches/mlx_lm_mtp/nemotron_h_model.py + nemotron_h_chain.py present (native nemotron_h MTP)
```

Engine-source claims below were read from this installed venv (`~/omlx-live/venv/...`), i.e. the
code the running oMLX 0.8.7 actually executes; they are verified reads, not upstream guesses.

## 2. Model facts (primary sources, fetched 2026-12-21)

Sources: HF model card + `config.json` + `generation_config.json` + HF API for
`nvidia/Nemotron-Labs-Cascade-3-30B-A3B` (URLs in §10).

- **Identity:** created 2026-12-18, lastModified 2026-12-19 (HF API). Post-trained from
  `nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-Base-BF16` with Cascade RL + MOPD across ~1M agentic
  environments (SWE, terminal, front-end, cybersecurity, 3D creation) — card Introduction.
- **Architecture:** `NemotronHForCausalLM`, `model_type: nemotron_h`; 31,577,937,344 params
  (HF safetensors metadata; BF16 release 63.16 GB across 13 shards). 52 layers:
  `hybrid_override_pattern` = `MEMEM*EMEMEM*EMEMEM*EMEMEM*EMEMEM*EMEMEMEM*EMEMEMEME` —
  counted: 23 Mamba-2 (`M`), 23 MoE (`E`), 6 attention (`*`). Hidden 2688; 128 routed experts,
  top-6 (`num_experts_per_tok: 6`) + 1 shared expert (intermediate 3712 vs routed 1856);
  32 attention heads / **2 KV heads**, head_dim 128; Mamba 64 heads × head_dim 64 ×
  ssm_state 128, conv_kernel 4, expand 2, n_groups 8; `mlp_hidden_act: relu2`; vocab 131,072;
  `max_position_embeddings: 1,048,576`. All from `config.json`.
- **No MTP head in the official release:** `config.json` has **no** `num_nextn_predict_layers`
  / `mtp_num_hidden_layers` key (full key list inspected). Same checkpoint-level gap as the
  Nemotron 3.5 Lightning base and Qwen3.8-27B (fleet precedent: `config/backends.yaml:893-901`).
  Speculative decoding therefore requires a sidecar (§5.2), not a flag.
- **Template & parsers:** ChatML (`<|im_start|>`/`<|im_end|>`); `enable_thinking` defaults
  **True**, `truncate_history_thinking` defaults **False** (multi-turn keeps prior reasoning);
  tool calls render in the **qwen3_coder XML grammar** (`<tool_call>` wrapping `<function=name>`
  with `<parameter=key>` value blocks), tool results in `<tool_response>` under a `tool` role —
  all read from the card's embedded `chat_template_jinja` (HF API). The repo ships
  `scripts/nano_v3_reasoning_parser.py` — a **vLLM/SGLang plugin**, not an engine builtin;
  the card's vLLM recipe passes
  `--reasoning-parser nano_v3 --reasoning-parser-plugin ... --tool-call-parser qwen3_coder`.
- **Sampling (card):** `temperature=1.0`, `top_p=0.95`, `top_k=-1` (disabled); SWE evals used
  mini-swe-agent 2.1.0, terminal evals mini-swe-agent 2.4.6 + Claude Code 2.1.332, both at
  1.0/0.95. `generation_config.json` itself carries no sampling defaults (only token ids).
- **License:** OpenMDW License Agreement v1.1 (`openmdw-1.1`), https://openmdw.ai/license/1-1/
  (§5.1). The incumbent `auto-daily` seat is Apache-2.0 (`config/portal.yaml:994`); Cascade
  is a different license.
- **Harness fit (card):** "For agentic coding, Cascade 3 supports mini-swe-agent, Claude Code,
  OpenCode, and OpenHands" — the `auto-coding::laguna` seat is exactly the opencode/Claude Code
  lane (`config/portal.yaml:1327-1328`).

### Publisher benchmarks vs Portal families (card table, fetched 2026-12-21 — NOT Portal results)

| Bench | Cascade-3 | Qwen3.6-35B-A3B | Qwen3.8-27B | Inkling2 Mini | Qwen4-35B-A3B |
|---|---|---|---|---|---|
| SWE Verified | **75.7** | 73.4 | — | 79.2 | — |
| SWE Pro V1 | 59.4 | 49.5 | **61.7** | — | — |
| SWE Pro V2 (Hard) | **79.2** | — | — | 77.9 | — |
| DeepSWE v1.1 | 55.4 | — | 42.2 | 48.2 | **61.8** |
| Terminal Bench 2.1 | 85.3 | 44.9 | 73.0 | 71.6 | **85.7** |
| Terminal Bench 4.0 | 19.1 | 0 | 3.3 | 5.6 | **19.9** |
| NL2Repo | **55.6** | 29.4 | 42.3 | — | 51.7 |
| CyberGym | **74.5** | 38.5 | 73.6 | — | — |
| BrowseComp | 70.5 | 66.0 | 70.5 | — | — |
| Tau3 | 72.9 | 67.2 | **75.5** | — | — |
| LiveCodeBench v6 | 84.2 | 80.4 | **90.3** | — | — |
| AIME26 | 93.8 | 92.7 | — | — | — |
| GPQA-Diamond | 84.8 | 86.0 | **89.2** | — | — |
| HLE (no tool) | 15.4 | 21.4 | **30.0** | — | — |

Reading: Cascade's edge is **agentic/terminal/repo-scale coding and cyber**; it is *not* a
uniform upgrade — Qwen3.8-27B (the `auto-coding` incumbent) and Qwen4 (the casefile incumbent)
beat it on several general-reasoning and one-shot coding benches. Harnesses differ from
Portal's instruments; per `docs/MODEL_SEAT_PROCESS.md` Rules 1–2 and
`docs/research/LANDSCAPE_20261218.md:7`, none of these numbers justifies a seat swap without a
live Portal receipt.

## 3. Portal code walk (HEAD anchors)

Incumbents and serving paths the candidate would touch:

| Seat | Incumbent (model_hint) | Anchors |
|---|---|---|
| `auto-daily` | `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k`; ctx 32768, think true, predict 8192, temp 1.0 / top_p 0.95 / top_k 64 | `config/portal.yaml:990,1000,1006,1010-1014`; routes `general` (`config/backends.yaml:1428-1429`) |
| `auto-daily::nemotron` | same GGUF tag, think false, predict 4096 | `config/portal.yaml:1210-1242` |
| `auto-coding` | `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` → oMLX alias `Qwen3.8-27B-oQ4e-mtp` (DFlash2 on); ctx 98304, think true, predict 32768 | `config/portal.yaml:1263,1270-1280`; alias `config/backends.yaml:974`; DFlash2 settings `config/backends.yaml:929-935`; routes `[coding, general]` (`config/backends.yaml:1430-1432`) |
| `auto-coding::laguna` | `portal5/laguna-xs21:q4_K_M-ctx128k` → oMLX alias `Laguna-XS-2.1-4bit`; ctx 131072, think null (template default), predict 16384, temp 1.0 / top_p 1.0 / top_k 20 / min_p 0.05 / repeat 1.05; `client_tools_only: true`; WFE 29/42, coding 9/9 | `config/portal.yaml:1326-1361`; alias `config/backends.yaml:961`; WFE plan shape `live/wfe/plans/laguna21_omlx.yaml:5-11` |
| `auto-security` | `Inkling-2-Mini-oQ4e-mtp` (oMLX), reasoning_effort low, predict 32768; Ollama fallback `inkling-2-mini:ctx256k`; router false (operator-selected only) | `config/portal.yaml:1890-1917`; `config/backends.yaml:1323-1325,127-128`; routes `[security, general]` (`config/backends.yaml:1436-1438`) |
| casefile: `security-reviewer` | `Qwen4-35B-A3B-oQ4e-mtp`, ctx 262144, effort low; owns `casefile_hunt/investigate/scope` | `config/portal.yaml:2944,2968,2998-3000` |
| casefile: `security-investigator` | `Qwen4-35B-A3B-oQ4e-mtp`, ctx 262144, effort high, internal (`expose_to_owui: false`) | `config/portal.yaml:3012-3028` |

(The brief's line estimates predate HEAD; the anchors above are re-resolved. The brief's
"casefile investigator seat at 2997-3018" is the `security-reviewer` casefile tool block plus
`security-investigator` at 3012-3028 on this HEAD.)

Serving mechanics that bind any candidate:

- **Nemotron GGUF registration precedent:** `config/backends.yaml:72-76` — the Lightning tag is
  registered in `ollama-general` with `supports_tools: true` and a sha256 pin (`b520a899…`).
  Its Modelfile is 4 lines: `FROM …:Q4_K_M`, `RENDERER nemotron-3-nano`,
  `PARSER nemotron-3-nano`, `PARAMETER num_ctx 32768`
  (`config/modelfiles/hf.co-bartowski-NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF-Q4_K_M-ctx32k.Modelfile:1-4`).
- **Renderer conformance gate:** `config/ollama_modelfiles/renderers.yaml:47-50` maps GGUF arch
  `nemotron_h_moe` → `nemotron-3-nano`/`nemotron-3-nano` (from 2 installed Lightning builds,
  `/api/show` 2026-10-30). The WFE pre-arm gate refuses an `hf.co` pull whose tag carries no
  RENDERER/PARSER while this table knows the pair (`renderers.yaml:1-9`). A Cascade GGUF arm
  must ship the same declared pair.
- **Think mapping:** the Pipeline injects the workspace's `think` as
  `chat_template_kwargs.enable_thinking` (`portal/platform/inference/router/validation.py:757-761`)
  — exactly the kwarg Cascade's template consumes. `think: null` (laguna) leaves the template
  default, which for Cascade is thinking **on**.
- **oMLX shadow + automatic Ollama fallback:** priority-10 oMLX groups with GGUF-hint aliases;
  when oMLX is unhealthy/rejects, `get_backend_candidates` falls back to Ollama
  (`config/backends.yaml:884-892,977-980`). A new seat hint needs an alias in the group the
  workspace routes to, or it silently runs Ollama-only (precedent: `config/backends.yaml:1035-1040`).
- **LoadGuard admission:** one unified-memory pool across both engines; headroom = oMLX
  `final_ceiling` − resident + idle Ollama − `LOAD_GUARD_MARGIN_GB` (default 2 GB); Ollama
  sizing = weights + per-layer KV at baked `num_ctx` (`OLLAMA_KV_CACHE_TYPE`, default q8_0),
  falling back to weights × `LOAD_GUARD_FACTOR` (1.25) when geometry is missing; oMLX cold
  loads admit only inside the engine's prefill-safe share
  (`portal/platform/inference/load_guard.py:54-66,117-120,473-533`).
- **Known limitations that bind this candidate:**
  - `P5-MODEL-64GB` — 64 GB gates on **total** params, not active; >100B-total MoE with >50 GB
    4-bit footprint is refused (`KNOWN_LIMITATIONS.md:878-899`). Cascade: 31.6B total, ~17–23 GB
    at Q4 → passes comfortably (§5.5).
  - `P5-OMLX-PREFIX-CACHE-001` — only one oMLX model stays resident; loading another unloads
    the current and deep-resets every cache (`KNOWN_LIMITATIONS.md:166-173`). Eval arms must
    run sequentially per engine; a prefix kept for one arm dies when the other loads.
  - `P5-OLLAMA-STREAM-ABORT-001` — Ollama's `qwen3coder` parser aborts on a malformed tool
    call and writes an error NDJSON inside a 200 body; the `nemotron-3.5-nano` parser
    delegates to it (`KNOWN_LIMITATIONS.md:182-192`). Cascade's Ollama arm inherits this
    rare-but-client-fatal risk because its tool grammar is the same qwen3_coder XML (§5.3).
  - `P5-OMLX-QWEN3CODER-TOOLTEXT-001` — resolved: the Pipeline salvages text-written tool
    calls (`salvage_text_tool_calls`, `portal/platform/inference/router/text_tool_calls.py:256`;
    `KNOWN_LIMITATIONS.md:913`). This covers the known oMLX qwen3_coder failure mode where a
    call preceded by prose is missed.
- **Seat ledger:** the open `auto-daily` cold-start question (incumbent Nemotron Lightning;
  candidates Qwen3.5-9B / Gemma-4-12B; live run pending) is a **different question** —
  Cascade-3 is the same 30B footprint class and cannot answer "much faster cold first token"
  (`docs/MODEL_SEAT_PROCESS.md:44`). This note does not touch that row.
- **Lightning precedent on this host:** the same `nemotron_h` family ran on oMLX with a real
  MTP sidecar at 70.0–70.3 tok/s vs 52.9–53.1 on the Ollama GGUF (76–87% draft accept),
  measured 2026-08-14 (`config/MODEL_CATALOG.md:2052`); the oMLX checkpoint was removed
  2026-12-04 after the seat switched to the GGUF tag (`config/backends.yaml:1023-1025`).
  DFlash2 on dense Qwen3.8-27B measured 44.6 vs 34.7/29.8 tok/s code on this M4 Pro,
  2026-12-18 (`config/backends.yaml:922-928`).

## 4. Artifact inventory (HF API tree reads, 2026-12-21)

Sizes are actual file sizes from each repo's `/api/models/<id>/tree/main` (GiB). "Downloads"
are HF API counters at read time — a trust signal, not a quality measure.

| Repo | Format | Key files (GiB) | Created (UTC) | Downloads | Trust notes |
|---|---|---|---|---|---|
| `bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF` | GGUF imatrix | Q4_K_M 23.03; Q4_K_S 20.91; Q5_K_M 24.41; Q6_K 31.25; Q8_0 31.28; bf16 split 58.84 | 12-21 15:43 | 0 (today) | Established publisher; llama.cpp **b13560**; full ladder + imatrix file present. **Now exists** — supersedes the brief's "not yet confirmed" |
| `mlx-community/Nemotron-Labs-Cascade-3-30B-A3B-MLX-4bit` | MLX affine 4-bit g64 | 4 shards, 16.57 total; `chat_template.jinja` + `config.json` present | 12-21 07:54 | 0 (today) | Org-standard conversion; README pins `mlx-lm==0.32.2` as tested (installed oMLX venv has 0.32.3.dev8 — newer) |
| `dsif2012/…-oQ4e` | oMLX oQ4e (4-bit g64 + 118 per-tensor 8-bit overrides) | 17.59 total | 12-19 | 338 | Publisher reports M5 Max cold load 0.82 s, decode 140.1 tok/s (`mlx_lm.stream_generate`), arithmetic sanity PASS. **dsif2012 is a contributing oMLX developer** (v0.8.7 release notes credit PRs #6580/#6581/#6593) |
| `dsif2012/…-MLX-4bit` / `…-oQ6e` / `…-oQ8e` / `…-MLX-8bit` | MLX / oMLX | 16.57 / 24.43 / 31.27 / 31.27 | 12-19 | 699 / 279 / 235 / 407 | Same collection; publisher M5 Max decode 183.6 / 128.1 / 120.0 / 119.6 tok/s (README table) |
| `MrKingLollipop/…-oQ4e-MTP` | oQ4e trunk + grafted/distilled MTP head | 18.3 total (head shard 0.70) | 12-20 | 120 | `config.json` declares `num_nextn_predict_layers: 1`; index carries real `mtp.layers.0.*` (eh_proj/enorm/hnorm + attention + MoE) — matches oMLX's verified nemotron_h head recipe. **Caveats:** license metadata says `nvidia-open-model-license-agreement` while upstream is OpenMDW-1.1; head grafted from Lightning then KL-distilled (publisher claim); ships a **modified** `chat_template.jinja` (publisher prefix-cache-exactness claim). All speed claims are M5 Max publisher figures |
| `leventct/…-DFlash2` (+ EXL3-8.0bpw twin) | DFlash2 draft, bf16 | 0.98 | 12-21 | 39 | `DFlash2DraftModel`, 5 layers, hidden 2688; repo tags target exllamav3/sglang/specforge. **Not usable on oMLX 0.8.7** (§5.2) |
| `netprojects/…-GGUF` | GGUF imatrix + LayerFit | Q4_K_M 22.83; Q4_K_XL 21.27; Q8_0 31.28; LayerFit 2–4-bit variants | 12-19 | 25,855 | Tagged `nemotron_h_moe`; also publishes LayerFit-MLX 2/2.5/3/4/6/8-bit |
| `Jpluethe/…-GGUF` | GGUF | Q4_K_M 22.83; Q4_0-experts-Q8_0 17.6 | 12-19 | 37,645 | High early downloads; no imatrix claim |
| `0xref/…-FiskQ-GGUF` | GGUF | IQ4_NL 17.25; MXFP4 15.94; Q5_0 20.32; Q5_0_XL 22.73 | 12-19 | 11,176 | FiskQ requant line |
| `mradermacher/…-GGUF` + `…-i1-GGUF` | GGUF (i1 = imatrix) | ladder | 12-20 / 12-21 | 13,585 / 40 | Established publisher |
| `unsloth` | — | **none** | — | — | HF API `author=unsloth&search=Cascade` returned `[]` on 2026-12-21 |
| Ollama library | — | **`nemotron-cascade-3` → HTTP 404** | — | — | `ollama.com/library/nemotron-cascade-2` **exists** (30b, 256K ctx, tools+thinking, 9 tags incl. `30b-mlx`, 221.7K pulls) — same-base predecessor, native Ollama support for the family |

Abliterated/uncensored derivatives also exist (`synthetic0x/…-Heretic`,
`BoldingBuilds/…-Abliterated-GGUF`, `Le-Labs/…-Uncensored`, etc., HF search 2026-12-21). They
are **not** recommended here: the seat matrix is the four production seats, refusal behavior
is a measured-seat property (`config/portal.yaml:1906`), and the direction filter forbids new
security architecture (`docs/research/LANDSCAPE_20261218.md:7`). Noted for completeness only.

## 5. Runtime compatibility audit

### 5.1 License — OpenMDW-1.1 vs the Apache-2.0 incumbents

Primary source: https://openmdw.ai/license/1-1/ (fetched 2026-12-21; page states last updated
2026-05-27). Operative terms, quoted:

- "permission is hereby granted, free of charge, to deal in the Model Materials **without
  restriction**, including under all copyright, patent, database, and trade secret rights" —
  covers use, modification, redistribution; **no** revenue cap, field-of-use, or
  commercial-use restriction (unlike the Krea/FIBO terms catalogued in
  `docs/research/LANDSCAPE_20261218.md:118-120`).
- Distribution must retain the agreement + copyright/origin notices.
- Patent/copyright-litigation termination clause (defensive carve-out for counter-suits).
- "does not impose any restrictions or obligations with respect to any use, modification, or
  sharing of any **outputs**".
- AS-IS, no warranty; user clears third-party rights.

**Verdict: compatible with Portal 5's privacy-first local-use posture.** For a local,
non-redistributing deployment the practical delta vs Apache-2.0 is the notice-retention duty
if weights are ever redistributed and the litigation-termination clause. Keep the license
file with any staged artifact. Flag: the MrKingLollipop sidecar's metadata names a *different*
license than upstream OpenMDW-1.1 — unresolved inconsistency; another reason it is an optional
arm, not the primary (§4).

### 5.2 oMLX 0.8.7 (installed engine, `~/omlx-live/venv`)

Verified reads from the installed package (paths relative to
`~/omlx-live/venv/lib/python3.13/site-packages/`):

- **Architecture support:** `mlx_lm/models/nemotron_h.py` implements the hybrid (pattern
  normalization lines 77–93; `relu2` MoE activation line 331 — matches Cascade's
  `mlp_hidden_act: relu2`). The same model code served Nemotron 3.5 Lightning on this host
  (§3 precedent). Cascade's config differs only in values the code already reads (1M
  `max_position_embeddings`, same hidden/layer/expert structure).
- **Tool parsing:** `mlx_lm/tool_parsers/qwen3_coder.py` is present — the exact parser for
  Cascade's XML tool grammar. oMLX trusts `tool_parser_type` from `tokenizer_config.json` and
  repairs stale `json_tools` labels against the template
  (`omlx/adapter/output_parser.py:355-407`). If a community conversion mislabels the parser,
  the fleet's fix pattern is an explicit `tool_parser_type` pin (precedent: the DeepSeek-R1
  parser install, `config/backends.yaml:983-1002`, `scripts/omlx/deepseek_r1_tool_parser.py` +
  `scripts/install_omlx_parsers.sh`). The Pipeline-side text-call salvage
  (`text_tool_calls.py:256`) covers the known prose-before-call miss.
- **Reasoning:** oMLX detects the thinking state from the rendered generation prompt / chat
  template (`omlx/server.py:5280,6798,7077`); no named `nano_v3` parser is needed — xgrammar
  0.2.9's builtin set has no nemotron/nano entry (checked), and `reasoning_parser` in
  `omlx/model_settings.py:582` is an optional xgrammar-builtin override. The card's `nano_v3`
  script is a vLLM/SGLang plugin (§2); on oMLX the `enable_thinking` template kwarg plus
  template-driven think splitting is the path, and the Pipeline already injects
  `enable_thinking` from the seat's `think` (`validation.py:757-761`).
- **MTP:** `_is_mtp_compatible` explicitly includes `model_type.startswith("nemotron_h")`
  (`omlx/utils/model_loading.py:1586-1616`), gated by `_has_mtp_heads`
  (`model_loading.py:1352-1364`: `mtp_num_hidden_layers` / `num_nextn_predict_layers` > 0).
  The native patch (`omlx/patches/mlx_lm_mtp/nemotron_h_model.py:1-22`) documents the verified
  head recipe — `[enorm(embed_next) ‖ hnorm(hidden)]` through `eh_proj`, attention + MoE block,
  Mamba conv/ssm state rollback at the confirmed/draft boundary. **Plain Cascade checkpoints
  have no head → MTP is a no-op** (config inspected, §2). The MrKingLollipop sidecar declares
  the head and carries the tensors → passes the gate; whether it activates and accepts on
  *this* host is unproven. Engine default for `nemotron_h` is **fixed depth 1** ("the stock
  nemotron_h head is depth-1 trained; the adaptive controller's exploration costs ~10%
  throughput", `model_loading.py:1136-1140`) — the sidecar card's `mtp_adaptive_max_depth: 3`
  recommendation deviates from that default and is a publisher claim to A/B, not to adopt.
- **DFlash:** `_DFLASH_BATCHED_MODEL_TYPES` (`model_loading.py:1506-1528`) lists
  qwen3_5/qwen3_5_moe/qwen3/qwen3_moe/laguna/mimo_v2(+flash) for the batched engine plus a VLM
  set; **`nemotron_h` is absent**, and `dflash_compatibility` (`model_loading.py:1536-1547`)
  returns unsupported with that list as the reason. → `leventct/…-DFlash2` cannot run on this
  engine for this target. (Consistent with the 2026-11-14 engine research: non-ngram
  speculation on Mamba2 hybrids was rejected across other engines too,
  `docs/engine_research/vllm_20261114.md:64`.)
- **Residency:** one oMLX model resident at a time; a second load wipes prefix caches
  (`KNOWN_LIMITATIONS.md:166-173`). oMLX 0.8.7 added "Keep One Model Loaded" and shared-prefix
  reuse for concurrent requests (release notes, §10) — helpful for agent fan-out, but the
  cross-model wipe still governs A/B sequencing.

### 5.3 Ollama 0.40.25 (live version read; source at tag v0.40.25)

- **Renderer/parser:** `model/renderers/renderer.go` registers `nemotron-3-nano`
  (→ `Nemotron3NanoRenderer`), `nemotron-3.5-nano`, `nemotron-3.5-super`.
  `model/parsers/nemotron3nano.go` handles the think channel and **delegates tool calls to
  `Qwen3CoderParser`** (`Init`: `p.toolParser = &Qwen3CoderParser{}`; content state routes
  through `p.toolParser.Add`). It tolerates a model that skips the closing think tag and opens
  a tool call directly (it scans for both markers), and honours `think` on/off via `thinkValue`.
  Sources: https://raw.githubusercontent.com/ollama/ollama/v0.40.25/model/parsers/nemotron3nano.go
  and https://raw.githubusercontent.com/ollama/ollama/v0.40.25/model/renderers/renderer.go
  (fetched 2026-12-21). **This answers the brief's parser question: Cascade's `qwen3_coder`
  tool calls need no custom parser on Ollama — the same `nemotron-3-nano` pair the Lightning
  Modelfile already uses wraps exactly that grammar.** No `nano_v3` reasoning parser exists in
  Ollama; thinking is handled by the same nemotron3nano think-channel state machine.
- **llama.cpp currency:** Ollama v0.40.25 (released 2026-12-19) bumps llama.cpp to **b13494**
  (PR #20676, https://github.com/ollama/ollama/releases/tag/v0.40.25). bartowski quantized
  Cascade with **b13560** (repo README). The GitHub compare `b13494...b13560` (66 commits,
  fetched 2026-12-21) contains **no nemotron_h loader change** — the only recurrent/MoE-adjacent
  commits are NemoChonk (Mistral 5) recurrent rollback (#35206) and Vulkan/OpenCL MoE kernels
  (#33745, #35146, #30183), none of which alter `nemotron_h_moe` CPU/Metal loading. The arch
  already loads on this host (Lightning tags resident, §1). **Reasoned conclusion: a Cascade
  GGUF should load on 0.40.25; unproven until a live pull+load** (orchestrator, §7).
- **Library status:** no `nemotron-cascade-3` library tag (404, §4). The official
  `nemotron-cascade-2` library build (same base model, same arch) ships tools+thinking and even
  a `30b-mlx` tag for Ollama's MLX runner — family-level support is established; a Cascade-3
  library tag may appear later and would then be the preferred Ollama artifact.

### 5.4 Template / multi-turn fit (both engines)

- Cascade keeps prior reasoning in history by default (`truncate_history_thinking=False`).
  In a long agentic loop this grows every turn's prompt. The template exposes
  `truncate_history_thinking=True` to drop pre-last-user reasoning; oMLX accepts it via
  `chat_template_kwargs` (the Pipeline passes seat kwargs through, `validation.py:757-761`
  pattern). Ollama's renderer builds the prompt itself — whether `nemotron-3-nano` truncates
  history thinking is **not verified**; the setup proof must capture a multi-turn request and
  diff it (Rule 3/4). The Lightning seat runs the same renderer family in production today,
  so the risk is bounded, but Cascade's longer traces make prompt growth worth measuring.
- The MrKingLollipop sidecar ships a **modified** template (publisher claims it fixes a
  `reasoning_content | trim` newline mismatch for exact prefix-cache hits). If that arm is
  ever staged, its template deviation must be diffed against upstream and judge-approved
  before rows count — a template change is a setup change (Rule 3).
- `preserve_thinking` / `cache_reasoning_output` are real oMLX per-model settings
  (`omlx/model_settings.py:573-578`, auto when the template supports them) — relevant to
  keeping tool-loop prefixes cache-exact on oMLX.

### 5.5 Memory footprint vs the 64 GB host and LoadGuard

Host: M4 Pro, 64 GiB unified (`sysctl hw.memsize` = 68719476736, §1).

**Weights (publisher disk sizes, §4):** MLX-4bit 16.57 GiB; oQ4e 17.59 GiB; oQ4e-MTP 18.3 GiB;
oQ6e 24.43 GiB; oQ8e/MLX-8bit 31.27 GiB; GGUF Q4_K_M 22.83–23.03 GiB; Q6_K 31.25 GiB;
Q8_0 31.28 GiB. The Lightning Q4_K_M tag's blob measures 23.7 GiB on this host (§1) — the
same size class Cascade's Q4_K_M will occupy.

**Context state (own arithmetic from `config.json`, labeled estimate):**
- Attention KV: 6 layers × 2 KV heads × 128 head_dim × 2 (K+V) = 3072 elements/token →
  fp16 ≈ 6 KiB/token: **192 MiB @32k, 576 MiB @96k, 768 MiB @128k**; at Ollama's default q8_0
  KV (`load_guard.py:421`) ≈ 102 / 306 / 408 MiB. Cross-check: the sidecar card claims 0.38 GB
  KV at 66K — consistent with 6 KiB/token × 66k ≈ 387 MiB (publisher figure, same arithmetic).
- Mamba-2 recurrent state: 23 layers × (64 heads × 64 head_dim × 128 state + conv
  3 × (5376 + 2×8×128)) ≈ 2.08 MiB/layer at fp32 → **≈ 48 MiB total per sequence, constant in
  context length** (vLLM's recipe pins `--mamba-ssm-cache-dtype float32`; engines may differ).
- Total state at 128k ≈ **0.85 GB** (fp16 KV + fp32 Mamba). The 1M trained ceiling is
  irrelevant to admission: no seat asks for it, and KV at 1M would be ~6 GB — still bounded,
  but prefill time, not memory, would be the wall.

**Admission:** LoadGuard estimates an Ollama cold load as weights + KV at baked `num_ctx`, or
weights × 1.25 when the hybrid geometry is not resolvable from `/api/show`
(`load_guard.py:473-533`) — for Q4_K_M that is ≈ 23.4 GiB (sized at 128k) to ≈ 28.8 GiB
(fallback), both inside the 64 GB pool minus stack residency and the 2 GB margin, with idle
eviction before refusal (`load_guard.py:67-69`). oMLX admits inside its prefill-safe share
(`load_guard.py:58-66`); a ~17.6–18.3 GiB resident + <1 GB state is the same class as the
Lightning oQ4e seat that ran here (20.3 GiB on disk, `config/backends.yaml:1025`). The
`P5-MODEL-64GB` guardrail (31.6B total ≪ 100B; ~17–23 GB Q4 ≪ 50 GB) passes
(`KNOWN_LIMITATIONS.md:882,897`). **No budget conflict found; co-residency, not size, is the
constraint** — one oMLX resident at a time (`KNOWN_LIMITATIONS.md:171`), and the eval must not
evict a production seat mid-row (WFE arms run sequentially, `scripts/wfe_campaign.sh:1-10`).

**Speed expectation (reasoned, unproven):** decode is bandwidth-bound on ~3B active params —
the same class as Lightning, which measured 52.9–53.1 tok/s (Ollama GGUF) and 70.0–70.3 tok/s
(oMLX + real MTP) on this M4 Pro (`config/MODEL_CATALOG.md:2052`). Publisher M5 Max figures
(112.6–140.1 tok/s plain; 121.1/105.6 tok/s 1K/8K with the sidecar) are a different chip and
do not transfer. Expect Lightning-class speed without MTP; the sidecar's gain on this host is
exactly what a live probe must measure.

## 6. Named seat-decision matrix (MODEL_SEAT_PROCESS Rule 1)

Each row names the seat, incumbent, the specific Portal gap/upside, the risk, and the verdict.
No compliance seat or corpus change is proposed; no non-casefile security architecture is
proposed (direction filter, `docs/research/LANDSCAPE_20261218.md:7`).

### Rank 1 — `auto-coding::laguna` (IDE / agentic coder) — **worth live eval**

- **Incumbent:** Laguna-XS-2.1 (`portal5/laguna-xs21:q4_K_M-ctx128k` → oMLX
  `Laguna-XS-2.1-4bit`), the default model for opencode/Claude Code in this repo; Portal WFE
  29/42, coding 9/9 (`config/portal.yaml:1326-1361`; `config/backends.yaml:911-914,961`).
- **Gap/upside:** this seat's job is the read→edit→verify tool loop, and Cascade is trained
  for exactly it (~1M agentic environments incl. terminal + front-end; card). Publisher edge
  over the incumbent's claimed 70.9 SWE-V: Cascade 75.7 SWE-V, 85.3 TB2.1, 55.6 NL2Repo,
  73.1 SWE-Multilingual — and the card explicitly supports the OpenCode/Claude Code harnesses
  this seat serves. 1M trained ceiling vs the seat's 128k window leaves headroom for large
  repo prompts. Lineage diversity: a non-Qwen, non-Poolside coder.
- **Risk:** (1) tool-loop stop behavior — XS.2 was replaced because it could not stop after a
  tool call on this stack (`config/portal.yaml:1328`); Cascade must pass the same probe.
  (2) Thinking-token latency in multi-turn loops (history thinking kept by default, §5.4).
  (3) Mamba/prefix-cache quirks: oMLX single-resident wipe (`KNOWN_LIMITATIONS.md:171`) and
  unproven recurrent-state reuse on long agent sessions. (4) Young quant ecosystem — every
  artifact is ≤3 days old; no community track record on this host. (5) `client_tools_only`
  seat: the client owns the tool loop, so parser fidelity on both engines is load-bearing.
- **Decision if it wins:** seat swap = one config edit (model_hint/alias) + 2–3 day real-use
  trial as the opencode default (Rule 7), revert on regression.
- **Budget sketch:** ≤ ~260 rows / ≤ 8 h (§7).

### Rank 2 — `auto-daily` (daily driver) — **worth live eval, conditional on rank 1's screen**

- **Incumbent:** Nemotron 3.5 Lightning 30B-A3B Q4_K_M-ctx32k, think on, predict 8192
  (`config/portal.yaml:990-1042`), seated 2026-11-06 at 28/28 vs Gemma 26/28.
- **Gap/upside:** same architecture/footprint class, strictly newer post-training: publisher
  gains on agentic coding, terminal, cyber, BrowseComp-class work while keeping ~3B active
  (speed class unchanged, §5.5). A capability upgrade without a memory-budget move. Once the
  rank-1 artifact is staged, the marginal cost of this A/B is small.
- **Risk:** (1) overthinking on trivial daily turns — RL-trained for long agentic traces;
  think-on latency at predict 8192 must not regress the seat's "fast everyday" contract.
  (2) Refusal/safety posture differs from Lightning (unmeasured). (3) License changes
  Apache-2.0 → OpenMDW-1.1 (§5.1 — acceptable, but it is a change). (4) **Does not answer the
  open cold-start ledger row** (`docs/MODEL_SEAT_PROCESS.md:44`): same 30B cold-load class;
  that question stays with its staged 9B/12B candidates.
- **Decision if it wins:** one config edit + 2–3 day real-use trial (Rule 7).
- **Budget sketch:** ≤ 56 rows / ≤ 4 h (§7), reusing the realuse_autodaily instrument.

### Rank 3 — `auto-coding` (one-shot code expert) — **defer**

- **Incumbent:** Qwen3.8-27B dense, oMLX oQ4e-mtp + DFlash2, 96k, think on; measured 15/16 vs
  Qwen3-Coder 5/16 on Portal's realuse instrument (`config/portal.yaml:1263-1280`); DFlash2
  code speed 44.6 tok/s measured on this host 2026-12-18 (`config/backends.yaml:922-928`).
- **Why defer:** the publisher table is mixed for the one-shot job — Cascade loses LCB v6
  (84.2 vs 90.3) and SWE Pro V1 (59.4 vs 61.7); its wins (terminal, DeepSWE, NL2Repo) are
  agentic, i.e. the laguna seat's job. No named Portal gap on one-shot generation. Revisit
  only if the rank-1 eval shows a large, general coding-quality win that plausibly transfers.
- **Risk if opened later:** dense→MoE swap changes the speed profile (DFlash2 does not apply
  to nemotron_h, §5.2); thinking budget at predict 32768.

### Rank 4 — `auto-security` — **skip (no named gap)**

- **Incumbent:** Inkling-2-Mini-oQ4e-mtp, effort low; measured 8/8 prompts in 116.9 s on the
  2026-11-24 QAT security bench incl. authorized JNDI+Sigma without hedging and preserved
  refusal behavior (`config/portal.yaml:1906-1912`).
- **Why skip:** CyberGym 74.5 vs Qwen3.8's 73.6 is a marginal publisher delta, not a Portal
  receipt; the seat's measured contract (parallel CVE tools, MITRE continuity, refusal
  preservation) has no named miss. Cascade's refusal behavior on authorized offensive-security
  prompts is unmeasured, and the seat's value is precisely that measured behavior. The
  abliterated derivatives (§4) are not a shortcut: the direction filter keeps security
  casefile-led, and swapping refusal posture is an operator decision, not a research default.
- **Reopen condition:** a named, reproduced miss on the live security bench or casefile work.

### Casefile seats (`security-reviewer`, `security-investigator`) — **skip (no named gap)**

- **Incumbent:** Qwen4-35B-A3B-oQ4e-mtp, 262k ctx (`config/portal.yaml:2944-3028`).
- **Why skip:** on the closest publisher benches Qwen4 matches or beats Cascade (TB2.1 85.7
  vs 85.3; TB4.0 19.9 vs 19.1; DeepSWE 61.8 vs 55.4); Cascade's NL2Repo edge is repo-building,
  not telemetry investigation. No named casefile gap; no compliance seat/corpus change is
  proposed anywhere in this note.

## 7. Live-eval handoff spec (orchestrator-owned; nothing here is applied)

Governing rules: `docs/MODEL_SEAT_PROCESS.md` Rules 1–9. All steps below are the
orchestrator's (weight pulls, Modelfile creation, `~/.omlx` settings, live turns, judge
grading). The lane's deliverable is this spec.

### 7.1 Staging (idle host; no production seat touched)

1. **oMLX candidate:** download `dsif2012/Nemotron-Labs-Cascade-3-30B-A3B-oQ4e` into
   `/Volumes/data01/omlx-models/Nemotron-Labs-Cascade-3-30B-A3B-oQ4e` (the fleet's oMLX model
   dir, `config/backends.yaml:935` pattern). Alternate if it fails to load:
   `mlx-community/Nemotron-Labs-Cascade-3-30B-A3B-MLX-4bit`. Keep the upstream license file.
2. **Ollama fallback:** `ollama pull hf.co/bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF:Q4_K_M`,
   then create derived tags with Modelfiles (drafts below). Record sha256 of the pulled blob
   for the registration pin (`config/backends.yaml:76` pattern).
3. **Bench lane only:** register the candidate in a `module: eval` bench workspace
   (`config/bench_workspaces.yaml` format, e.g. `bench-nemotron-cascade3`) and a bench backend
   entry with `PROMOTE_POLICY=confirm` (precedent: `config/backends.yaml:903-905`). **No
   production workspace hint, alias, or route changes before a win.** After config edits:
   `./launch.sh sync-config` (live checkout only), rebuild if `config/portal.yaml` changed.
4. **Optional speed arm (only after the plain arm passes its screen):**
   `MrKingLollipop/Nemotron-Labs-Cascade-3-30B-A3B-oQ4e-MTP`. Before any row: diff its
   modified `chat_template.jinja` against upstream, resolve the license-metadata mismatch,
   and have the judges approve the deviation (§5.4). Do not stage it as the primary.

**Modelfile drafts (research only — not written to `config/modelfiles/`):**

```text
# laguna-seat fallback tag (128k, matches the seat window)
FROM hf.co/bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF:Q4_K_M
RENDERER nemotron-3-nano
PARSER nemotron-3-nano
PARAMETER num_ctx 131072
PARAMETER temperature 1.0
PARAMETER top_p 0.95

# daily-seat fallback tag (32k, matches the seat window)
FROM hf.co/bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF:Q4_K_M
RENDERER nemotron-3-nano
PARSER nemotron-3-nano
PARAMETER num_ctx 32768
PARAMETER temperature 1.0
PARAMETER top_p 0.95
```

Card `top_k=-1` (disabled) has no direct Ollama Modelfile spelling; leave `top_k` unset in the
draft and let the settings audit report the served-vs-card delta (`live/wfe/settings_audit.py`
served_vs_card pattern, `config/bench_workspaces.yaml:11` precedent) rather than guessing a
value. The renderer/parser pair is mandatory: the conformance gate refuses an `hf.co` arm
without it (`config/ollama_modelfiles/renderers.yaml:1-9,47-50`).

**`omlx_settings` draft (research only — not written to `~/.omlx/model_settings.json`):**

```yaml
# plain oQ4e arm
mtp_enabled: false            # no head in the checkpoint; flag would no-op (§5.2)
chat_template_kwargs:
  enable_thinking: true       # laguna seat think:null -> template default ON anyway
  truncate_history_thinking: false   # template default; A/B true only as a named latency lever
# preserve_thinking / cache_reasoning_output: leave auto (model_settings.py:573-578)
# MTP sidecar arm, if ever staged: mtp_enabled: true; engine default is fixed depth 1
# (model_loading.py:1136-1140); the card's mtp_adaptive_max_depth: 3 is a publisher claim —
# A/B it, do not adopt it silently.
```

**Sampling:** candidate arms run the card values (temp 1.0, top_p 0.95, top_k disabled) —
card-by-purpose precedent (`config/portal.yaml:1330`). The laguna incumbent keeps its own
seated sampling (top_p 1.0 / top_k 20 / min_p 0.05 / repeat 1.05); the daily incumbent keeps
temp 1.0 / top_p 0.95 / top_k 64, think on, predict 8192. Controls are not re-tuned.

### 7.2 Setup proof (Rule 3 — before any row counts)

1. Bring the stack up (`./launch.sh up`; the Pipeline was down at this lane's read time, §1).
2. One real task per seat through the **real Open WebUI UI** (natural language, no forced tool
   calls): an opencode-style read→edit→verify task on the laguna bench arm; an everyday
   document/summary task on the daily bench arm. Capture the Pipeline-side request as the
   reference (Rule 3), including the rendered prompt: verify ChatML boundaries, the tools XML
   block, the think opener, and multi-turn history handling (§5.4).
3. Run the WFE conformance audit (`live/wfe/settings_audit.py` via `scripts/wfe_campaign.sh`)
   — renderer gate, served-vs-card sampling, template/parser match — and the campaign canary
   (`--canary`, one row per arm, SETUP-vs-MODEL classification; `scripts/wfe_campaign.sh:14-18`).
4. Independent judges approve the setup and grading plan before rows count (Rules 3, 8).

### 7.3 Rows, controls, judges, decision criteria

**Rank 1 — laguna seat.** Instrument: the laguna-seat WFE that scored XS.2.1 29/42 (coding
9/9) — plan shape `live/wfe/plans/laguna21_omlx.yaml` (workload `auto-coding::laguna`, home
`coding`, discovery `compliance_agentic`), challenger arm = the staged oMLX id, incumbent
control = `Laguna-XS-2.1-4bit` in the same run. Budget: canary first, then n=3 paired blocks,
**cap ~260 rows / 8 h**; stop on instrument drift (campaign exit 5 semantics,
`scripts/wfe_campaign.sh:20-25`). Every row: Pipeline-side request diffs clean against the
live reference AND the incumbent reproduces its known result in the same run, else void
(Rule 4). Add one explicit stop-after-tool-call probe row class (the XS.2 failure mode,
`config/portal.yaml:1328`) and one long-session prompt-growth observation (§5.4).
**Pass:** challenger strictly ahead on the instrument total with coding subset ≥ 9/9, zero
tool-loop stop failures, judges concur; then a 2–3 day real-use trial as the opencode default
(Rule 7). **Tie / valid-inconclusive / any setup-void pattern → keep Laguna** (Rules 6, 9);
two valid inconclusive runs close the question.

**Rank 2 — daily seat (only if rank 1 passes its screen).** Instrument: the
realuse_autodaily production-settings instrument (think on / predict 8192, n=28 per arm —
`config/portal.yaml:995-996,1007-1009`), incumbent control = the Lightning ctx32k tag in the
same run, challenger = Cascade at card sampling, think on, predict 8192, ctx 32768. Budget:
**56 rows / 4 h** + judge grading. Measure per-turn wall-clock and thinking-token share on
short turns as a first-class outcome (the seat's contract is "fast everyday"). **Pass:**
quality ≥ incumbent (or judge-graded tie) AND no short-turn latency regression; then Rule 7
trial. **Otherwise keep Lightning.** The open cold-start ledger row is untouched either way.

**Judges (Rule 8):** independent frontier models, briefed with the same evidence and no
orchestrator recommendation; prefer free/prepaid tiers (the GLM/Codex/Kimi-tier pattern used
in the seat ledger's closed rows, `docs/MODEL_SEAT_PROCESS.md:40-43`); metered only when
those disagree. The orchestrator does not judge its own setup; the operator breaks ties.

**Void handling (Rule 6):** grading void → regrade stored rows; setup void → fix, re-prove,
rerun (not against the model); two setup voids on one seat → live trial instead of a third
run. "Unproven — keep the incumbent" is a final answer (Rule 9).

## 8. Stop-condition check, blockers, and what would unblock

The brief's stop condition is "primary sources cannot confirm `nemotron_h` + `qwen3_coder`
tool-parser compatibility on oMLX or Ollama, or no trustworthy MLX/GGUF quant exists".
**Neither holds:**

- oMLX 0.8.7 ships the `nemotron_h` model code and the `qwen3_coder` tool parser, and the
  same family ran in production on this host (§5.2, §3 precedent).
- Ollama 0.40.25's `nemotron-3-nano` parser delegates to `Qwen3CoderParser` — the exact
  grammar Cascade emits (§5.3, source-verified).
- Trustworthy quants exist: bartowski (imatrix, full ladder), mlx-community (org conversion),
  dsif2012 (oMLX contributor, verified load on M5 Max) — §4.

**Unproven items (findings, not blockers) and their unblockers:**

| Unproven | What would prove it |
|---|---|
| Any Cascade quant loads and generates on this M4 Pro / oMLX 0.8.7 | Orchestrator stages §7.1 + one canary row (§7.2) |
| Cascade GGUF loads on Ollama 0.40.25's b13494 (quantized at b13560) | `ollama pull` + `/api/show` + one `/api/chat` tool probe; source diff says plausible (§5.3) |
| Community GGUF/MLX templates match upstream (renderer drift) | Setup-proof request diff against the upstream template reference (Rule 3) |
| Tool-loop stop behavior on this stack (XS.2 failure mode) | Named probe rows in the laguna instrument (§7.3) |
| MTP sidecar acceptance/speed on this host; its modified template; its license metadata | Optional arm only after plain passes; template diff + judge approval first (§7.1.4) |
| Multi-turn prompt growth / prefix reuse with Mamba state on both engines | Long-session observation rows (§7.3); oMLX `X-oMLX-Cache` / first-token timing, not cache.read (`KNOWN_LIMITATIONS.md:173`) |
| Refusal behavior on authorized security prompts | Only if `auto-security` is ever opened with a named gap (§6 rank 4) |
| DFlash2 draft on oMLX for nemotron_h | Would need an upstream oMLX release adding `nemotron_h` to `_DFLASH_BATCHED_MODEL_TYPES`; not a Portal action (§5.2) |

If the primary oQ4e fails to load, the fallback order is mlx-community 4bit → netprojects
Q4_K_XL/Q4_K_M (GGUF, Ollama arm) — a failed load is a result, not a prompt to keep guessing
(engine-research precedent, `docs/engine_research/mlxserve_20261114.md:304`).

## 9. What this note does not change

Every enabled module, model, seat, route, `config/portal.yaml`, `config/backends.yaml`,
`config/modelfiles/`, persona roster, and live service stays as it is. No weights were
downloaded, converted, or loaded; no live turn was sent; no Modelfile or `omlx_settings`
draft here was applied. No compliance seat/corpus change and no non-casefile security
architecture is proposed. The open `auto-daily` cold-start ledger row keeps its staged
candidates. The only file this lane adds is this note.

## 10. Dated source list (all fetched 2026-12-21)

Primary (external):

- https://huggingface.co/nvidia/Nemotron-Labs-Cascade-3-30B-A3B (card README)
- https://huggingface.co/api/models/nvidia/Nemotron-Labs-Cascade-3-30B-A3B (metadata, template, siblings)
- https://huggingface.co/nvidia/Nemotron-Labs-Cascade-3-30B-A3B/raw/main/config.json
- https://huggingface.co/nvidia/Nemotron-Labs-Cascade-3-30B-A3B/raw/main/generation_config.json
- https://huggingface.co/api/models?search=Nemotron-Labs-Cascade-3&limit=100 (ecosystem census)
- https://huggingface.co/api/models?author=unsloth&search=Cascade (empty)
- HF tree APIs (`/api/models/<id>/tree/main?recursive=true`) for: bartowski/…,
  mlx-community/…-MLX-4bit, dsif2012/…-oQ4e, dsif2012/…-MLX-4bit,
  MrKingLollipop/…-oQ4e-MTP, leventct/…-DFlash2, netprojects/…-GGUF, Jpluethe/…-GGUF,
  0xref/…-FiskQ-GGUF (all `Nemotron-Labs-Cascade-3-30B-A3B` variants)
- https://huggingface.co/bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF/raw/main/README.md (b13560, ladder)
- https://huggingface.co/dsif2012/Nemotron-Labs-Cascade-3-30B-A3B-oQ4e/raw/main/README.md (sizes, M5 Max figures)
- https://huggingface.co/MrKingLollipop/Nemotron-Labs-Cascade-3-30B-A3B-oQ4e-MTP/raw/main/README.md
- https://huggingface.co/MrKingLollipop/Nemotron-Labs-Cascade-3-30B-A3B-oQ4e-MTP/raw/main/config.json (num_nextn_predict_layers: 1)
- https://huggingface.co/MrKingLollipop/Nemotron-Labs-Cascade-3-30B-A3B-oQ4e-MTP/raw/main/model.safetensors.index.json (mtp.* tensors)
- https://huggingface.co/mlx-community/Nemotron-Labs-Cascade-3-30B-A3B-MLX-4bit/raw/main/README.md (mlx-lm 0.32.2 tested)
- https://huggingface.co/mlx-community/Nemotron-Labs-Cascade-3-30B-A3B-MLX-4bit/raw/main/config.json
- https://huggingface.co/dsif2012/Nemotron-Labs-Cascade-3-30B-A3B-oQ4e/raw/main/config.json (118 8-bit overrides)
- https://huggingface.co/leventct/Nemotron-Labs-Cascade-3-30B-A3B-DFlash2/raw/main/config.json (DFlash2DraftModel)
- https://openmdw.ai/license/1-1/ (license text)
- https://ollama.com/search?q=cascade ; https://ollama.com/library/nemotron-cascade-2 ;
  https://ollama.com/library/nemotron-cascade-3 (404)
- https://github.com/ollama/ollama/releases/tag/v0.40.25 (llama.cpp b13494, PR #20676)
- https://raw.githubusercontent.com/ollama/ollama/v0.40.25/model/parsers/nemotron3nano.go
- https://raw.githubusercontent.com/ollama/ollama/v0.40.25/model/renderers/renderer.go
- https://api.github.com/repos/ollama/ollama/contents/model/renderers?ref=v0.40.25 (+ parsers)
- https://api.github.com/repos/ggml-org/llama.cpp/compare/b13494...b13560 (66 commits, no nemotron_h loader change)
- https://api.github.com/search/commits?q=repo:ggml-org/llama.cpp+nemotron (recent nemotron commits)
- https://github.com/jundot/omlx/releases/tag/v0.8.7 (release notes; dsif2012 PR credits; DFlash model list; Keep One Model Loaded)

Repo anchors (HEAD `33b26f4e8`): `config/portal.yaml`, `config/backends.yaml`,
`config/modelfiles/hf.co-bartowski-NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF-Q4_K_M-ctx32k.Modelfile`,
`config/ollama_modelfiles/renderers.yaml`, `config/bench_workspaces.yaml`,
`config/MODEL_CATALOG.md:2052`, `portal/platform/inference/load_guard.py`,
`portal/platform/inference/router/validation.py`,
`portal/platform/inference/router/text_tool_calls.py`, `KNOWN_LIMITATIONS.md`,
`docs/MODEL_SEAT_PROCESS.md`, `docs/research/LANDSCAPE_20261218.md`,
`docs/engine_research/vllm_20261114.md`, `docs/engine_research/mlxserve_20261114.md`,
`live/wfe/plans/laguna21_omlx.yaml`, `live/wfe/dimensions.yaml`, `scripts/wfe_campaign.sh`.

Installed-engine reads (`~/omlx-live/venv/lib/python3.13/site-packages/`): `omlx` 0.8.7
(`utils/model_loading.py:1136-1140,1352-1364,1506-1547,1586-1616`;
`adapter/output_parser.py:355-407`; `model_settings.py:573-582`; `server.py:5280,6798,7077`;
`patches/mlx_lm_mtp/nemotron_h_model.py:1-22`), `mlx_lm` 0.32.3.dev8
(`models/nemotron_h.py:77-93,331`; `tool_parsers/qwen3_coder.py` present), xgrammar 0.2.9.

Live reads (2026-12-21, quoted in §1): Ollama `/api/version` + `/api/tags`, oMLX
`/v1/models/status` (401), Pipeline `/health` (connection refused), `sysctl`, venv dist-info
listings, `/Volumes/data01/omlx-models` listing.
