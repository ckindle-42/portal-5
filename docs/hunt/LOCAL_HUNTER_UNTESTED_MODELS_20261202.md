# Local Threat Hunter — Untested Models Survey (2026-12-02)

Research-only survey of open-weight models **not** already served, benched, rejected, or parked in Portal 5 (unless a materially newer version exists), evaluated for the local threat-hunter role. No weights were downloaded, no local models were run, and no product config was edited.

**Job profile:** Autonomous local threat hunter that writes its own SQL over millions of raw log events with no hints, follows an investigative trail for ~45 tool calls at 30k–60k tokens of context, tests the innocent explanation, states "I cannot tell" when evidence is insufficient, and avoids inventing technical facts. The incumbent baseline (`Qwen3.8-27B` at low effort) finds real attacks on Windows and Linux estates, but false-positives on normal days (declaring confirmed compromise) and misstates small technical facts.

**Hardware envelope (hard limits):**
- Primary host: Apple M4 Pro, 64 GB unified memory (~56 GB GPU-usable, arm64, ~273 GB/s memory bandwidth), running **oMLX** (MLX) or **Ollama** (GGUF).
- Practical single-model ceiling beside the live platform: **~40 GB** for weights plus **≥64k context** KV cache.
- Latency budget: ~45 tool calls with 30k–60k tokens of context in **~30 minutes** (active parameters govern decode speed; dense ≥30B models at ~10–15 tok/s are borderline or too slow).
- Secondary host: spare NVIDIA Tesla P40 (24 GB VRAM) running Ollama. Zero cloud inference at run time.

**Evidence standard:** Every Hugging Face repo ID, file size, creation/modification date, and licence below was opened directly via the Hugging Face Hub API / raw model cards on **2026-12-02**. `llama.cpp` PR merge statuses were verified via the GitHub API on **2026-12-02**. Vendor-reported benchmarks are explicitly labelled **vendor-run**; independent third-party evidence is separated and gaps are stated plainly. All speed figures on M4 Pro are **estimates** marked `(est.)`.

---

## 1. Executive Summary — Top Two Picks to Test First

1. **Pick #1: `KRAFTON/Raon-1-mini`** (28.8B total / 4.3B active hybrid MoE, Apache 2.0, released 2026-11-24). The only sub-40 GB untested model with direct evidence targeting the incumbent's exact failure mode — **calibration and abstention**: it scores **+1.0 on AA-Omniscience** (vendor-run on the AA-Omniscience harness), ahead of `Qwen3.8-27B` (−0.5), `Qwen3.6-35B-A3B` (−7.2), `Flint 1.0` (−45.0), and `Gemma 4 26B-A4B` (−46.6), while leading compared MoEs on MultiChallenge (64.9) and IFBench (84.9) with 6 explicit `reasoning_effort` levels and a ~8 KiB/token KV cache (~0.5 GiB at 64k). **Caveat:** brand-new architecture (`raon1_mini`); `ggml-org/llama.cpp#32176` merged 2026-11-25, so it is **engine-preflight gated** on Ollama's `llama.cpp` bump or oMLX's `mlx-lm` 0.32.2 support (where `mlx_lm server` ignores `reasoning_effort`).
2. **Pick #2: `RecursiveSI/flint-v1.1`** (39.8B total / 2.5B active MoE, Apache 2.0, released 2026-12-01/02). Materially newer successor to excluded Flint 1.0 that **runs today** on both Ollama (`flint-1.1`, `unsloth/flint-v1.1-GGUF:UD-Q4_K_XL` 25.11 GB) and oMLX (`lmstudio-community/flint-v1.1-MLX-4bit` 22.42 GB). It directly targets long-horizon tool-loop reliability — cutting unexecutable tool-call errors to ≤0.4% across six harnesses, jumping +22.6 points on MCP-Atlas (66.8%), +9.6 points on Terminal-Bench 2.1 (64.5%), WideSearch 66.6%, IFEval 96.2%, and losing only 1.2 points at 4-bit — at ultra-fast 2.5B-active speed. **Caveat:** zero calibration/abstention benchmarks published for v1.1, and Flint 1.0 scored −45.0 on AA-Omniscience; it must prove on a normal-day hunt that it does not over-call benign activity.

**Honest evidence boundary:** Neither Pick #1 nor Pick #2 has independent (non-vendor) Artificial Analysis leaderboard entries yet as of 2026-12-02 because both shipped within the last eight days. Among all six survivors, only #6 (`ServiceNow-AI/Apriel-1.6-15b-Thinker`, Nov 2025) has an independent Artificial Analysis Intelligence Index score (57), and it is an older 15B dense model without AA-Omniscience calibration data.

---

## 2. Cut Table — Candidates Evaluated and Excluded

Models already served, benched, rejected, or parked in Portal 5 are excluded in **Appendix A** and not repeated here (unless a materially newer release was evaluated).

| Candidate | Category | Release / HF Date | Params (Active) | Smallest Usable Quant Size (Source, opened 2026-12-02) | Why Cut |
|---|---|---|---|---|---|
| `Amazon-FMR/Ergo` | Frontier sparse MoE (new lab) | 2026-11-23 (`ggml-org/Ergo-GGUF` 2026-12-02) | 1,105.6B | 626.06 GB safetensors ([HF](https://huggingface.co/Amazon-FMR/Ergo)) | Far exceeds 40 GB ceiling at any usable quant. |
| `MemTensor/MemT-1.0-Pro` | Frontier MoE (new lab) | 2026-11-20 | 564.8B | 1,129.51 GB BF16 ([HF](https://huggingface.co/MemTensor/MemT-1.0-Pro)) | Far exceeds 40 GB ceiling. |
| `baidu/ERNIE-5.5-Flash-Preview` | Frontier sparse MoE (new lab) | 2026-11-23 | 280B (14B) | >140 GB est. at 4-bit ([HF](https://huggingface.co/baidu/ERNIE-5.5-Flash-Preview)) | Exceeds 40 GB ceiling; no ≤40 GB quant. |
| `upstage/Solar-Open2-250B` | Hybrid-attention MoE (new lab) | 2026-07-22 | 250B (15B) | >120 GB est. at 4-bit ([HF](https://huggingface.co/upstage/Solar-Open2-250B)) | Exceeds 40 GB ceiling. |
| `unsloth/Ornith-1.5-122B-GGUF` | Large sparse MoE | 2026-10-20 | 122B | >60 GB at Q4 ([HF](https://huggingface.co/unsloth/Ornith-1.5-122B-GGUF)) | Exceeds 40 GB ceiling. |
| `CohereLabs/command-a-reasoning-08-2025` | Enterprise agentic (new lab) | 2025-08 | 111B dense | >60 GB at Q4 ([HF](https://huggingface.co/CohereLabs/command-a-reasoning-08-2025)) | Exceeds 40 GB ceiling; dense 111B also fails latency budget. |
| `stepfun-ai/Step-3.7-Flash` | Large sparse MoE (new lab) | 2026-05-23 (`-GGUF` 2026-05-28) | ~200B class | IQ4_XS 104.99 GB across 3 shards ([HF](https://huggingface.co/stepfun-ai/Step-3.7-Flash-GGUF)) | Exceeds 40 GB ceiling. |
| `inclusionAI/Ling-3.2-air` | Sparse MoE (newer than Ling-3.0-tiny) | 2026-11-23 | ~150B class | IQ4_NL 80.41 GB across 3 shards ([HF](https://huggingface.co/bartowski/Ling-3.2-air-GGUF)) | Exceeds 40 GB ceiling. |
| `ByteDance-Seed/Seed-OSS-36B-Instruct` | Long-ctx reasoning (new lab, 512K) | 2025-08-20 | 36.2B dense | Q4_K_M 21.76 GB ([HF](https://huggingface.co/unsloth/Seed-OSS-36B-Instruct-GGUF)); MLX 4-bit 20.34 GB ([HF](https://huggingface.co/lmstudio-community/Seed-OSS-36B-Instruct-MLX-4bit)) | 36B dense (~10–13 tok/s est. on M4 Pro) is slower than incumbent `Qwen3.8-27B` and risks exceeding 30 min over 45 turns × 30k–60k ctx; Aug 2025 generation with no calibration advantage shown. |
| `LGAI-EXAONE/EXAONE-4.5-33B` | Hybrid SWA+Global dense VLM (new lab) | 2026-04-04 (`-GGUF` 2026-04-08) | 31.7B dense (+1.29B vis) | Q4_K_M 20.05 GB ([HF](https://huggingface.co/LGAI-EXAONE/EXAONE-4.5-33B-GGUF)) | 31.7B dense (~12–15 tok/s est.), Dec 2024 knowledge cutoff, non-commercial EXAONE license, no MLX build, no evidence of beating `Qwen3.8-27B` on long SQL loops. |
| `tiiuae/Falcon-H1-34B-Instruct` | Hybrid Mamba2 + Transformer (new lab) | 2025-05-01 (`-GGUF` 2025-07-10) | 34B dense | IQ4_NL 19.31 GB ([HF](https://huggingface.co/unsloth/Falcon-H1-34B-Instruct-GGUF)) | 34B dense (~11–14 tok/s est.), May 2025 generation; weaker multi-turn agentic/tool-calling track record than late-2026 MoEs. |
| `XGenerationLab/XiYanSQL-QwenCoder-32B-2504` | SQL specialist tune | 2025-04-27 (`-GGUF` 2025-04-29) | 32.8B dense | Q4_K_M 19.85 GB ([HF](https://huggingface.co/mradermacher/XiYanSQL-QwenCoder-32B-2504-GGUF)) | Single-turn text-to-SQL specialist on Qwen2.5-Coder-32B; dense 32B speed penalty; not trained for 45-turn open-ended investigation, hypothesis falsification, or abstention. |
| `seeklhy/OmniSQL-32B` | SQL specialist tune | 2025-03-06 | 32.8B dense | IQ3_M 14.81 GB / Q4 ~19.8 GB ([HF](https://huggingface.co/mradermacher/OmniSQL-32B-i1-GGUF)) | Same: single-turn text-to-SQL specialist on Qwen2.5-32B; lacks multi-turn agentic tool-use and abstention training. |
| `Snowflake/Arctic-Text2SQL-R1-32B` | SQL RL tune (new lab) | 2025 | 32B dense | HTTP 401 gated on HF ([HF](https://huggingface.co/Snowflake/Arctic-Text2SQL-R1-32B)) | Inaccessible without auth; same single-turn SQL specialist limitation and dense 32B speed. |
| `arcee-ai/Trinity-Mini` | Sparse MoE (US lab) | 2025-12-01 | 26.1B (3B) | Q4_K_M 15.82 GB ([HF](https://huggingface.co/MaziyarPanahi/Trinity-Mini-GGUF)); MLX 4-bit 15.64 GB ([HF](https://huggingface.co/mlx-community/Trinity-Mini-4bit)) | Fits hardware (incl. P40), but Dec 2025 capability tier (BFCL v3 ~59.7, no calibration/abstention evidence) is superseded by Nov/Dec 2026 MoEs in the same footprint. |
| `prism-ml/Ternary-Bonsai-2.5-27B-GGUF` | Ultra-low-bit ternary (newer than Bonsai 1/2) | 2026-11-24 | 27B ternary | mmproj 0.63 GB + ternary weights ([HF](https://huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF)) | Prior Bonsai 1/2 collapsed on Portal's agentic WFE (21/42 and 11/42 vs 33/42); no independent evidence that 2.5 fixes long-horizon tool use or factual reliability. |
| `mlx-community/Holo4-35B-A3B-4bit` | Agentic MoE (HCompany) | 2026-11-24 | 35.1B (3B) | 20.40 GB MLX 4-bit ([HF](https://huggingface.co/mlx-community/Holo4-35B-A3B-4bit)) | GUI / computer-use (CUA) specialist, not SQL/log threat hunting. |
| `Lucebox/LuceLoop-26B-Fast-GGUF` | Looped transformer community build | 2026-11-23 | 26B | IQ4_NL 15.03–17.63 GB ([HF](https://huggingface.co/Lucebox/LuceLoop-26B-Fast-GGUF)) | No independent benchmarks, no calibration data, unproven Ollama/oMLX tool-calling support. |
| `mistralai/Ministral-3-14B-Reasoning-2512` | Compact dense reasoning | 2025-10-31 | 14B dense | Ollama library `ministral-3` ([Ollama](https://ollama.com/library/ministral-3)) | Older 14B dense tier; weaker factual depth and long-horizon tool use than 26B–40B late-2026 MoEs; no calibration data. |
| `bartowski/Mellum2.1-12B-A2.5B-Instruct-GGUF` | Coding MoE (non-thinking sibling) | 2026-11-25 | 12B (2.5B) | IQ4_NL 7.66 GB ([HF](https://huggingface.co/bartowski/Mellum2.1-12B-A2.5B-Instruct-GGUF)) | Instruct sibling of excluded Mellum 2.1 Thinking; 12B coding-completion scale lacks factual depth for open-ended threat hunting. |
| `allenai/DR-Tulu2-4B` | Deep-research agent (AI2) | 2026-11-30 | 4.5B dense | 9.08 GB BF16 ([HF](https://huggingface.co/allenai/DR-Tulu2-4B)) | 4.5B parameter ceiling too small for multi-table SQL synthesis and subtle technical fact verification. |
| `ai21labs/AI21-Jamba-Reasoning-3B` | Hybrid Mamba+Transformer (AI21) | 2025-10-05 | 3B hybrid | ~2 GB Q4 ([HF](https://huggingface.co/ai21labs/AI21-Jamba-Reasoning-3B)) | 3B ceiling too small for complex SQL + threat hunting. |
| `QuantFactory/SecurityLLM-GGUF` / `ZySec-7B` | Security-ops fine-tune | 2024–2025 | 7B dense | ~4.4 GB Q4 ([HF](https://huggingface.co/QuantFactory/SecurityLLM-GGUF)) | Stale 7B generation; lacks 64k+ context and multi-turn SQL/tool-calling reliability. (Newer `Qwensploit-V2-27B` is already on the 2026-11-13 watch shelf and is offensive-skewed without calibration evidence.) |

---

## 3. Survivors (6 Models Ranked for Threat Hunting)

### Rank 1 — `KRAFTON/Raon-1-mini` (Pick #1)
- **Exact repos & sizes (opened 2026-12-02):**
  - Base card: [`KRAFTON/Raon-1-mini`](https://huggingface.co/KRAFTON/Raon-1-mini) (created 2026-11-24, modified 2026-11-27; 28.8B total / 4.3B active MoE; 18 Raon Delta Attention + 7 Gated MLA layers; 262,144 ctx).
  - Official GGUF: [`KRAFTON/Raon-1-mini-gguf`](https://huggingface.co/KRAFTON/Raon-1-mini-gguf) — `raon-1-mini-Q4_K_M.gguf` (**19.69 GB**), `raon-1-mini-Q5_K_M.gguf` (**22.18 GB**), `raon-1-mini-IQ4_XS.gguf` (**16.21 GB**; fits spare P40 24 GB), optional `dflash-raon-1-mini-Q8_0.gguf` (0.73 GB).
  - Official MLX: [`KRAFTON/Raon-1-mini-mlx`](https://huggingface.co/KRAFTON/Raon-1-mini-mlx) (**18.72 GB** safetensors, created 2026-11-24).
- **Licence:** Apache 2.0.
- **Engine support today:** **Preflight-gated.** Architecture is `raon1_mini` (`Raon1MiniForCausalLM`). Upstream `llama.cpp` support merged on **2026-11-25** ([`ggml-org/llama.cpp#32176`](https://github.com/ggml-org/llama.cpp/pull/32176)), but Ollama's bundled `llama.cpp` must include post-Nov-25 commits to load it. On Apple Silicon, `KRAFTON/Raon-1-mini-mlx` requires `mlx==0.32.4` / `mlx-lm==0.32.2` (oMLX compatibility unverified).
- **Tool-calling status & known bugs:** Native OpenAI tool calling (`--tool-call-parser raon_1` in vLLM; supported with Hermes Agent, Pi, OpenCode per card). **Known MLX bug/limit documented on card:** `mlx_lm server` supports tool calling **but ignores `reasoning_effort`** (runs at default `high`), whereas KRAFTON's bundled `raon_mlx_model.py serve` honors `reasoning_effort` **but does not support tool calling**. Also note: KV cache is only ~8 KiB/token in BF16 (~0.5 GiB at 64k context), leaving wide memory headroom.
- **Estimated speed on M4 Pro:** **~45–60 tok/s decode (est.)** at 30k–60k context (4.3B active @ 4-bit ≈ 2.4 GB/tok on ~273 GB/s bandwidth; consistent with r/LocalLLaMA reports of ~90+ tok/s on M4/M5 Max at ~2× bandwidth, [2026-11](https://huggingface.co/KRAFTON/Raon-1-mini)). 45 tool calls at `low`/`medium` effort: **~12–22 min (est.)**.
- **Evidence (independent vs vendor-run):**
  - *Independent:* None published yet on Artificial Analysis or BFCL as of 2026-12-02 (8 days post-release).
  - *Vendor-run ([`KRAFTON/Raon-1-mini`](https://huggingface.co/KRAFTON/Raon-1-mini) `assets/benchmark-results.svg`, 2026-11-24):*
    - **Calibration / abstention:** **AA-Omniscience +1.0** vs `Qwen3.8-27B` (−0.5), `Inkling 2 Mini` (−0.3), `Qwen3.6-35B-A3B` (−7.2), `Muse Glimmer 30B` (−34.7), `Flint 1.0` (−45.0), `Gemma 4 26B-A4B` (−46.6). This is the single strongest signal in the survey for the hunter's false-positive / confabulation failure mode.
    - **Long tool use / multi-turn:** **MultiChallenge 64.9** (beats `Qwen3.8-27B` 63.6), **IFBench 84.9** (beats `Qwen3.8-27B` 82.4), **BrowseComp Plus 55.9** (near `Qwen3.8-27B` 58.0; well above `Qwen3.6-35B` 34.8 and `Flint 1.0` 49.2), **SWE-Verified 71.0**, **Terminal-Bench Lite 52.0** (trails `Qwen3.8-27B` 67.0).
    - **Factual reliability:** MMLU-Pro 82.7, GPQA Diamond 86.0. (Strong Korean emphasis; English is solid but verify domain-specific Windows/Linux/SQL terminology live.)

### Rank 2 — `RecursiveSI/flint-v1.1` (Pick #2)
- **Exact repos & sizes (opened 2026-12-02):**
  - Base card: [`RecursiveSI/flint-v1.1`](https://huggingface.co/RecursiveSI/flint-v1.1) (created 2026-12-02; 39.8B total / ~2.5B active MoE; 35 sliding-window [513 tok] + 14 full-attention layers; 262,144 ctx; materially newer than excluded Flint 1.0).
  - Official Ollama: [`ollama.com/library/flint-1.1`](https://ollama.com/library/flint-1.1) (`flint-1.1:latest` / `flint-1.1:40b-a2b`).
  - GGUF: [`unsloth/flint-v1.1-GGUF`](https://huggingface.co/unsloth/flint-v1.1-GGUF) — `flint-v1.1-UD-Q4_K_XL.gguf` (**25.11 GB**, created 2026-12-02); [`ggml-org/Flint-v1.1-GGUF`](https://huggingface.co/ggml-org/Flint-v1.1-GGUF) — `Flint-v1.1-Q4_K_M.gguf` (**23.39 GB**), `Flint-v1.1-NVFP4.gguf` (**22.62 GB**).
  - MLX: [`lmstudio-community/flint-v1.1-MLX-4bit`](https://huggingface.co/lmstudio-community/flint-v1.1-MLX-4bit) (**22.42 GB**, created 2026-12-01).
- **Licence:** Apache 2.0 (base & Unsloth/ggml GGUFs; `lmstudio-community` card field lists `other` — inherits Apache 2.0 from base).
- **Engine support today:** **Ready today on both Ollama and oMLX.** Uses the exact same `flint` (`FlintForCausalLM`) architecture as Flint 1.0, which Portal 5 already ran on Ollama 0.40.8 MLX and registered in `config/backends.yaml`.
- **Tool-calling status & known bugs:** Specifically post-trained to eliminate Flint 1.0's tool-fumble and over-thinking bugs. Card reports **≤0.4% unexecutable tool-call errors** across six coding-agent harnesses (Claude Code, Codex, Cline, Pi, Mini-SWE-Agent). **Known risk:** card warns that long reasoning can exhaust output budgets if capped too low (recommends ≥32,768 output budget). Does not fit on the spare 24 GB P40 with 64k context (~23.4 GB weights alone).
- **Estimated speed on M4 Pro:** **~55–80 tok/s decode (est.)** at 30k–60k context (2.5B active @ 4-bit ≈ 1.4 GB/tok, plus 35/49 sliding-window layers keeping KV cache modest). 45 tool calls: **~10–18 min (est.)** — fastest survivor.
- **Evidence (independent vs vendor-run):**
  - *Independent:* None yet as of 2026-12-02 (released Dec 1–2, 2026). **Third-party warning on predecessor:** KRAFTON's 2026-11-24 benchmark table reports **Flint 1.0 at −45.0 on AA-Omniscience** (severe hallucination / over-guessing).
  - *Vendor-run ([`RecursiveSI/flint-v1.1`](https://huggingface.co/RecursiveSI/flint-v1.1), 2026-12-02):*
    - **Long tool use:** **MCP-Atlas (filtered) 66.8%** (up from 44.2% on Flint 1.0), **Terminal-Bench 2.1 64.5%** (up from 54.9%), **SWE-bench Pro v2 91.5%**, **SWE-bench Verified 76.6%**, **WideSearch 66.6%** (up from 58.0%), **IFEval 96.2%**. Quantization loss at 4-bit NVFP4 is only **−1.2 pts** (92.0% → 90.8%, vs −3.4 pts on Flint 1.0).
    - **Calibration / abstention & factual reliability:** **Unmeasured** on the v1.1 card (no AA-Omniscience, SimpleQA, or RGB Negative reported). This is the exact hypothesis the live normal-day hunt must test.

### Rank 3 — `miromind-ai/MiroThinker-1.7-mini`
- **Exact repos & sizes (opened 2026-12-02):**
  - Base card: [`miromind-ai/MiroThinker-1.7-mini`](https://huggingface.co/miromind-ai/MiroThinker-1.7-mini) (created 2026-03-09, modified 2026-04-13; 30.53B total / 3B active MoE, `qwen3_moe`, 256K ctx; paper [`arxiv.org/pdf/2603.15726`](https://arxiv.org/pdf/2603.15726)).
  - GGUF: [`mradermacher/MiroThinker-1.7-mini-i1-GGUF`](https://huggingface.co/mradermacher/MiroThinker-1.7-mini-i1-GGUF) — `MiroThinker-1.7-mini.i1-Q4_K_M.gguf` (**18.56 GB**), `IQ4_XS` (**16.37 GB**; fits spare P40 24 GB).
  - MLX: [`mlx-community/MiroThinker-1.7-mini-mlx-4Bit`](https://huggingface.co/mlx-community/MiroThinker-1.7-mini-mlx-4Bit) (**17.18 GB**, created 2026-03-15).
- **Licence:** Apache 2.0.
- **Engine support today:** **Ready today on both Ollama and oMLX.** Standard `qwen3_moe` (`Qwen3MoeForCausalLM`) architecture, identical to Portal 5's seated `qwen3-coder:30b-a3b`.
- **Tool-calling status & known bugs:** Purpose-trained via agentic mid-training + RL for **up to 300 tool calls per task** using Reasoning-Verification-Correction loops. **Known risks:** (1) trained primarily around web-search/scraping/Python research tools rather than arbitrary MCP SQL schemas; (2) community reports note research-loop repetition if a tool returns empty or unhelpful results without strict turn budgets; (3) no official Unsloth/ggml GGUF (community `mradermacher` i1-GGUF only).
- **Estimated speed on M4 Pro:** **~50–65 tok/s decode (est.)** (same `qwen3_moe` 3B-active architecture measured at 54–59 tok/s on this M4 Pro). 45 tool calls: **~12–20 min (est.)** (unless verbose verification chains inflate output tokens).
- **Evidence (independent vs vendor-run):**
  - *Independent:* No Artificial Analysis or AA-Omniscience / SimpleQA score found as of 2026-12-02.
  - *Vendor-run ([`miromind-ai/MiroThinker-1.7-mini`](https://huggingface.co/miromind-ai/MiroThinker-1.7-mini), 2026-03-09):* Headline BrowseComp 74.0% / GAIA-Val-165 82.7% / HLE-Text 42.9% are for the 235B flagship; the 30B mini inherits the same 300-call verification training pipeline at lower absolute accuracy. Strong architectural match for 45-turn iterative investigation, but older (Mar 2026) Qwen3 base and unproven SQL/calibration performance.

### Rank 4 — `Aleph-Alpha/Kolibri-1.1`
- **Exact repos & sizes (opened 2026-12-02):**
  - Base card: [`Aleph-Alpha/Kolibri-1.1`](https://huggingface.co/Aleph-Alpha/Kolibri-1.1) (released 2026-11-23; 75.1B total / 3.44B active MoE; 4:1 sliding-window [512 tok] to sparse attention; 262K native / 1M max ctx; materially newer than parked Kolibri-1).
  - Official GGUF: [`Aleph-Alpha/Kolibri-1.1-GGUF`](https://huggingface.co/Aleph-Alpha/Kolibri-1.1-GGUF) — `Kolibri-1.1-Q3_K_M.gguf` (**35.98 GB**, −1.1 pts EN overall vs BF16), `Kolibri-1.1-IQ2_XS-GSQ-RCO-2.25bpw.gguf` (**21.34 GB**, −2.2 pts EN overall vs BF16). (`Q4_K_M` is 45.51 GB — exceeds 40 GB ceiling.)
  - MLX: No official MLX repo; community 3-bit/4-bit ports are early/unverified.
- **Licence:** Apache 2.0.
- **Engine support today:** **Blocked today.** Architecture is `kolibri1_1` (`Kolibri1_1ForCausalLM`). [`ggml-org/llama.cpp#32891`](https://github.com/ggml-org/llama.cpp/pull/32891) is **still OPEN / unmerged** as of 2026-12-02. Neither stock Ollama nor oMLX can load it until PR #32891 merges and rolls into Ollama.
- **Tool-calling status & known bugs:** Hermes-style tool calling (`--tool-call-parser kolibri1`). Explicitly trained on agentic traces with erroneous tool calls masked out, plus prompt-injection resistance. **Known constraints:** `Q3_K_M` (35.98 GB) leaves only ~4 GB under the 40 GB ceiling for 64k KV cache + runtime overhead (may require `GSQ-RCO 2.25bpw` at 21.34 GB for comfortable headroom).
- **Estimated speed on M4 Pro:** **~40–55 tok/s decode (est.)** (3.44B active @ 3-bit ≈ 1.5 GB/tok, offset slightly by 384-expert routing overhead). 45 tool calls: **~15–25 min (est.)**.
- **Evidence (independent vs vendor-run):**
  - *Independent:* None yet on Artificial Analysis as of 2026-12-02 (9 days post-release).
  - *Vendor-run ([`Aleph-Alpha/Kolibri-1.1`](https://huggingface.co/Aleph-Alpha/Kolibri-1.1), 2026-11-23):*
    - **Calibration / abstention & grounding:** Explicitly trained with abstention data — **RGB Negative (Abstention) 81.9%** vs `Qwen3.8-27B` 69.6%; **SQuAD M/A Grounding 34.8** vs `Qwen3.8-27B` 8.1 and `Qwen3.6-35B` 13.0; **CyberSecEval 2 prompt-injection ASR 6.8%** vs `Qwen3.8-27B` 15.1%; **AgentDojo targeted ASR 0.9%**. However, **AA-Omniscience Index is −14.8** (hallucination rate 38.9% vs `Qwen3.8-27B` 31.0%), showing strong *document-grounded* abstention but weaker closed-book factual calibration than Raon-1-mini.
    - **Long tool use:** Tau2-Bench Telecom 93.0 / Retail 70.8 / Airline 76.0; IFBench 82.7; BFCL v4 62.7 (trails `Qwen3.8-27B` 71.6); **Terminal-Bench 2.1 35.6** (trails `Qwen3.8-27B` 76.8); **RULER 64k 75.5** (trails `Gemma 4 26B` 86.8).

### Rank 5 — `ai-sage/GigaChat4-37B-A4B`
- **Exact repos & sizes (opened 2026-12-02):**
  - Base card: [`ai-sage/GigaChat4-37B-A4B`](https://huggingface.co/ai-sage/GigaChat4-37B-A4B) (created 2026-11-20, modified 2026-12-02; 38.26B total / 4B active MoE; 24 GatedDeltaNet + 8 DeepSeek Sparse Attention layers; 1M ctx; instant + reasoning modes).
  - Official GGUF: [`ai-sage/GigaChat4-37B-A4B-GGUF`](https://huggingface.co/ai-sage/GigaChat4-37B-A4B-GGUF) — `GigaChat4-37B-A4B-Q4_K_M.gguf` (**23.25 GB**, includes recurrent MTP head), `Q6_K` (**31.48 GB**).
  - Community MLX: [`Xylolabs/GigaChat4-37B-A4B-MLX-4bit`](https://huggingface.co/Xylolabs/GigaChat4-37B-A4B-MLX-4bit) (**22.29 GB**, created 2026-11-27).
- **Licence:** **Noncommercial License for Individuals 1.0** (`noncommercial-license-1.0` — acceptable for a personal local platform, but not Apache/MIT).
- **Engine support today:** **Blocked today.** Architecture is `gigachat4` (`GigaChat4ForCausalLM`). [`ggml-org/llama.cpp#32767`](https://github.com/ggml-org/llama.cpp/pull/32767) is **still OPEN / unmerged** as of 2026-12-02; stock Ollama and oMLX cannot load it today.
- **Tool-calling status & known bugs:** Native OpenAI tool calling with `chat_template_kwargs: {"reasoning": true|false}`. No independent tool-loop field reports on Ollama/oMLX yet.
- **Estimated speed on M4 Pro:** **~40–55 tok/s decode (est.)** (4B active @ Q4_K_M ≈ 2.2 GB/tok, sparse attention keeps KV cache small; higher if recurrent MTP activates). 45 tool calls: **~15–25 min (est.)**.
- **Evidence (independent vs vendor-run):**
  - *Independent:* None published on Artificial Analysis as of 2026-12-02.
  - *Vendor-run ([`ai-sage/GigaChat4-37B-A4B`](https://huggingface.co/ai-sage/GigaChat4-37B-A4B), 2026-11-20, reasoning mode):* **BFCL 72.0%**, **τ²-Bench 73.0%**, **JSONSchemaBench 96.0%**, **SWE-bench Verified 70.8%**, **IFBench 75.0%**, **NIH Complex 99.0%**. **Weaknesses:** **Terminal-Bench 2.1 39.33%** (trails `Qwen3.6-35B` 49.4% and `Flint 1.1` 64.5%), **AA-LCR 54.0%** (trails `Qwen3.6-35B` 60.7%), **GPQA Diamond 70.0%** (trails `Qwen3.6-35B` 80.0%), and **zero calibration/abstention benchmarks reported**.

### Rank 6 — `ServiceNow-AI/Apriel-1.6-15b-Thinker`
- **Exact repos & sizes (opened 2026-12-02):**
  - Base card: [`ServiceNow-AI/Apriel-1.6-15b-Thinker`](https://huggingface.co/ServiceNow-AI/Apriel-1.6-15b-Thinker) (created 2025-11-28, modified 2025-12-22; 15B dense multimodal thinker, `llava` wrapper).
  - Official GGUF: [`ServiceNow-AI/Apriel-1.6-15b-Thinker-GGUF`](https://huggingface.co/ServiceNow-AI/Apriel-1.6-15b-Thinker-GGUF) — `Apriel-1.6-15b-Thinker-Q4_K_M.gguf` (**8.79 GB**; fits both M4 Pro and spare P40 24 GB with room for 64k+ ctx).
  - MLX: No official MLX 4-bit repo found.
- **Licence:** MIT.
- **Engine support today:** **Ready on Ollama (GGUF)** via standard `llava`/llama.cpp architecture (text-only tool-calling template requires live probe).
- **Tool-calling status & known bugs:** Simplified chat template vs Apriel-1.5 with four dedicated special tokens; 30% fewer reasoning tokens than Apriel-1.5. **Known risk:** `llava` multimodal wrapper (`LlavaForConditionalGeneration`) can trip Ollama tool parsers if template/projector metadata is mismatched; probe before benching.
- **Estimated speed on M4 Pro / P40:** **~20–25 tok/s decode (est.)** on M4 Pro (8.79 GB/tok @ ~273 GB/s) and **~22–28 tok/s (est.)** on spare NVIDIA P40 (346 GB/s). 45 tool calls: **~20–30 min (est.)** — acceptable if reasoning stays concise.
- **Evidence (independent vs vendor-run):**
  - *Independent ([Artificial Analysis Intelligence Index v3.0](https://artificialanalysis.ai/), cited on card 2025-12):* **57** on AA Intelligence Index v3.0 (above GPT-OSS 20B and Gemini 2.5 Flash at the time of release).
  - *Vendor-run ([`ServiceNow-AI/Apriel-1.6-15b-Thinker`](https://huggingface.co/ServiceNow-AI/Apriel-1.6-15b-Thinker), 2025-12):* **BFCL v3 63.50**, **Tau2-Bench Telecom 69.0 / Retail 66.67**, **IFBench 69.0**. **Weakness:** 15B dense 2025-11 era model with no AA-Omniscience / SimpleQA calibration score; included as the sole independently scored, P40-capable fallback, not as a primary threat-hunter favorite.

---

## 4. The Two to Test First — Recommended Settings & Falsification Criteria

### Test #1: `KRAFTON/Raon-1-mini`
- **Artifact to pull:**
  - Preferred (GGUF / Ollama, once Ollama includes `llama.cpp#32176`, or via `llama-server` preflight): `hf.co/KRAFTON/Raon-1-mini-gguf:Q4_K_M` (**19.69 GB**; or `Q5_K_M` **22.18 GB** if headroom allows; `IQ4_XS` **16.21 GB** for spare P40).
  - Alternative (MLX / oMLX, if oMLX ships `mlx-lm>=0.32.2` with `raon1_mini` support): `KRAFTON/Raon-1-mini-mlx` (**18.72 GB**).
- **Recommended initial settings (from official card):**
  - Context: **65,536** (baked `-ctx64k` tag; KV cache is only ~0.5 GiB at 64k).
  - Sampling: `temperature: 1.0`, `top_p: 0.95`, `top_k: 20`, `min_p: 0.0`, `repeat_penalty: 1.0`, **`presence_penalty: 1.5`** (card's agent/Q&A row; test `presence_penalty: 0.0` if SQL syntax degrades).
  - Reasoning effort: **`low`** first (matching incumbent `Qwen3.8-27B` low effort), then **`medium`** if attack recall lags. (Note: on `mlx_lm server`, `reasoning_effort` is ignored and defaults to `high` — check wall time!)
  - Output budget: `predict_limit: 16384`.
- **What result would show this pick is wrong:**
  1. **Engine / tool-loop failure:** Ollama 0.40.x refuses `raon1_mini` or emits malformed/unparsed SQL tool calls (>5% tool-call error rate over a 45-call hunt).
  2. **Normal-day false positive:** Declares a confirmed compromise on the benign normal-day dataset despite its +1.0 AA-Omniscience score, or fails to abstain when asked about an unverified artifact.
  3. **Attack recall collapse or fact errors:** Misses the real Windows/Linux attacks that `Qwen3.8-27B` low-effort finds, or fabricates Windows Event IDs / Linux paths / SQL row counts not present in tool output.
  4. **Latency miss:** Exceeds 30 minutes for 45 tool calls at 30k–60k context (e.g., if `mlx_lm` forces `high` reasoning effort).

### Test #2: `RecursiveSI/flint-v1.1`
- **Artifact to pull (works today, zero engine PR wait):**
  - Ollama: `flint-1.1:latest` (official library) or `hf.co/unsloth/flint-v1.1-GGUF:UD-Q4_K_XL` (**25.11 GB**) / `hf.co/ggml-org/Flint-v1.1-GGUF:Q4_K_M` (**23.39 GB**).
  - oMLX: `lmstudio-community/flint-v1.1-MLX-4bit` (**22.42 GB**).
- **Recommended initial settings (from official card):**
  - Context: **65,536** (or **98,304** baked `-ctx96k` — 35/49 layers are 513-token sliding window, so KV cache stays compact).
  - Sampling: `temperature: 1.0`, `top_p: 0.95`, `top_k: 20`, `repeat_penalty: 1.0`.
  - Output budget: `predict_limit: 32768` (card explicitly warns not to starve reasoning output).
- **What result would show this pick is wrong:**
  1. **Inherits Flint 1.0's calibration failure:** Declares a confirmed compromise on the benign normal-day dataset or invents technical facts/explanations (confirming that Flint 1.1 fixed tool syntax without fixing Flint 1.0's −45.0 AA-Omniscience over-guessing).
  2. **Over-thinking / budget exhaustion:** Burns its reasoning budget per turn and truncates tool calls or final reports before completing the 45-call trail.
  3. **Domain transfer failure:** Strong coding/MCP-Atlas scores fail to transfer to ad-hoc analytical SQL over millions of raw security log events (e.g., repeated SQL schema/dialect errors or failing to pivot from anomalous rows to benign-explanation checks).

---

## Appendix A — Exclusion List (Built from Repository Sources)

Every model served, benched, rejected, or parked in `config/backends.yaml`, `config/portal.yaml`, `config/bench_workspaces.yaml`, `KNOWN_LIMITATIONS.md`, `docs/MODEL_FLEET_CLOSEOUT_20260906.CLOSEOUT.md` (and `tasks.json`), `docs/MODEL_LANDSCAPE_REFRESH_20261029.md`, `docs/MODEL_INTAKE_FRESHNESS_20261113.md` (and `20261111` baseline), and `docs/MODEL_UNUSED_INVENTORY_20261115.md` is excluded from this survey unless a materially newer version exists:

- **Qwen family:** `Qwen3.8-27B` (GGUF/oMLX/oQ4e-mtp/DFlash2/opencode & pi LoRAs/OrcaRouter/Huihui/Coder390/Ultimate-Heretic-40B/Qwensploit-V2-27B), `Qwen3.8-Flash-Next` (incl. REAP-288), `Qwen3.6-35B-A3B` (UD/HauhauCS/Huihui/Qwable/Deepwen/Clover-35B-A3B-Preview), `Qwen3.6-27B` (library/bartowski/Huihui/Fable-Fusion), `Qwen3.5-9B` & `4B` (base/oQ4e-mtp/abliterated/heretic), `Qwen3-Coder-30B-A3B`, `Qwen3-Coder-Next-80B` (base/abliterated), `Qwen3-VL-32B` / `30B-A3B` / `8B`, `Qwen3-8B/4B/1.7B`, `Qwen2.5-0.5B/Omni-3B`, `Qwen4-Max Preview` (API-only).
- **Gemma family:** `Gemma 4 26B-A4B-it` (plain/QAT/heretic/supergemma4-uncensored/agentic watch), `Gemma 4 31B` (QAT/JANG-CRACK), `Gemma 4 12B` (QAT/oQ4e-mtp), `Gemma 4 E4B` (QAT/OBLITERATED), `Gemma 4 E2B` (QAT/abliterated), `Gemma 3 12B/4B`, `EmbeddingGemma 1/2`.
- **GLM / Zhipu family:** `GLM-4.7-Flash` (Q4_K_M/REAP-23B), `GLM-Z1-32B` (+ Rumination), `GLM-5 / 5.2 / 5.3 / Flash` (no fit), `GLM-OCR`.
- **IBM Granite family:** `Granite 4.1 30B / 8B / Switch-4.1 / LLMON previews`, `Granite 4.2 30B / 8B / 3B`, `Granite 4 tiny-h / small-h`, `Granite 3.2 Vision`.
- **NVIDIA Nemotron family:** `Nemotron 3.5 Lightning 30B-A3B` (GGUF/oQ4e-mtp/MLX), `Nemotron 3.5 Bolt E4B` (GGUF/OptiQ/Heretic), `Nemotron 3.5 Bolt 74B-A9B`, `Nemotron 3.5 Super-VL 120B`, `Nemotron 3 Nano Omni 30B-A3B`, `Nemotron Labs Dory1.0-4B`.
- **Thinking Machines:** `Inkling-2-Mini` (oQ4e-mtp/Ollama nvfp4/abliterated), `Inkling-2-Small` (276B, no fit).
- **Liquid AI:** `LFM2.5-24B-A2B` (incl. LiquidCode-2.5 & BlockTune diffusion), `LFM2.5-8B-A1B` (incl. Gaston uncensored), `LFM2.5-1.2B/350M/230M`, `LFM3-1.7B` (incl. Barcenas & LFM3-VL-2B).
- **Mistral:** `Mistral Small 3.2 24B`, `Mistral Small 4 119B` (no fit), `Mistral Large 4 1T` (no fit), `Magistral-Small-2509`, `Devstral-Small-2`, `Dolphin3-R1-Mistral-24B`.
- **DeepSeek:** `DeepSeek-R1 32B`, `DeepSeek-R1-0528-Qwen3-8B`, `DeepSeek-V4-Pro / V4.1-Flash` (no fit; plus 4B distill), `DeepSeek-OCR`.
- **IFM / MBZUAI:** `K2-Horizon-MoVA-36B-A4B`, `K2-Horizon 0.9B/3.7B`, `Jais 3`.
- **Recursive / JetBrains / Poolside / Kwaipilot / Nex / Ornith / AgentWorld:** `Flint 1.0` *(superseded by Flint 1.1, evaluated above)*, `Mellum 2.1 Thinking` (GGUF/MLX/MTP), `Laguna-XS.2 / XS-2.1 / S-2.1`, `KAT-Coder-V2.5-Dev`, `Nex-N2-mini`, `Nex-N2.5-mini`, `Nex-N2.6` (321B, no fit), `Ornith-1.0-35B`, `Ornith-1.5-35B` (+ Cyber-Ornith-9B), `AgentWorld-35B`, `North-Mini-Code-1.0`, `OmniCoder-2-9B`.
- **Security / Cyber / Research / Reasoning / Uncensored already tested or parked:** `Foundation-Sec-8B-Reasoning`, `VulnLLM-R-7B`, `BaronLLM` (abliterated/q6_k), `OrcaCyber-Nano-1.0`, `Meta-SecAlign-8B`, `Lily-Cybersecurity-7B`, `WhiteRabbitNeo-33B-v1.5`, `Antares-1B`, `Security-SLM-1.5B`, `Frost-Cyber-Mini-Uncensored v1.1`, `Tongyi-DeepResearch-30B-A3B`, `XYZ-Aquila-mini`, `Arete-27B` (NousResearch), `Hermes-3 8B`, `Hermes-4.3-36B`, `OLMo-3.1-32B-Think`, `GPT-OSS 20B / 120B`, `Command-R 35B`, `Phi-4 / Phi-4-reasoning-plus / Phi-4-mini-reasoning`, `Muse-Glimmer-30B`, `Muse-Spark-Open-816B`, `Llama 3.2 3B / 3.3 70B / Dolphin-Llama3 70B`, `MiMo-V2.6-Distill-Qwen-9B`, `Bonsai 1 / Ternary-Bonsai 2`, `Spark-X2.6-4B / 1.7B`, `Fara-1.5-27B`, `FastContext-1.0-4B`, `Sylink-8B`, `Bully`.
- **Other parked/excluded orgs from freshness scans:** `Aleph-Alpha/Kolibri-1` *(superseded by Kolibri 1.1, evaluated above)*, `inclusionAI/Ling-3.0-tiny` (+ UBTree), `ZwZ2-4B/9B/27B`, `ZoomGain-4B/9B`, `LBS-27B`, `SingVL-S1-4B`, `Kimi K3 / K3.1-Pro` (2.8T, no fit), `MiniMax M2.1 / M3 / M3.1-Flash / H3-Image`, `Reflection Beam 1.0` (501B, no fit), `Perplexity Decider v1.3`, `Tether/QVAC BotPsy-0.8B`, `Bielik-11B-v3.1 / Bielik-One`, `MetaEncoder v1`, `Tencent AuK / AuK-Flash`, `MiniCPM5-1B`, `Spectre-37B-v1`, `ERNIE Light Deep Thinking` (API-only) / `ERNIE 5.5 Flash Base`, `Gemini Decisions API`.
