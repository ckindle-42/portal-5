# Landscape survey — 2026-12-05

Window: public releases and notes dated **2026-10-06 through 2026-12-05**. Pages were fetched on **2026-12-05**. Every score below is the publisher's number unless the line says who else measured it. A vendor table is a hypothesis for a live trial, not a seat change.

No weights were downloaded. Nothing here was run on the Portal stack.

Seat names are the checkpoints and workspace hints in `config/backends.yaml` and `config/portal.yaml` as read on this date. "Needs an A/B" means a seated model stays until a live instrument says otherwise.

## Seats this survey argues with

| Seat | What it serves today | Why it is in this note |
| --- | --- | --- |
| `security-reviewer`, `security-investigator` | `Qwen4-35B-A3B-oQ4e-mtp` (oMLX). Context 262144. Reviewer `reasoning_effort: low`; investigator `high`. | The hunt seat. Public weights are one day old (2026-12-04). |
| `auto-coding` | `Qwen3.8-27B-oQ4e-mtp`, Ollama fallback `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` | Main coding seat. Harness LoRAs `:opencode` and `:pi` sit on the same checkpoint. |
| Laguna coding variant | `Laguna-XS-2.1-4bit` / `portal5/laguna-xs21:q4_K_M-ctx128k` | The other agentic coding arm. |
| DFlash coding persona | `Qwen3.8-27B-4bit` + DFlash2 | Speculative-decoding path. oMLX-only. |
| `general-fast` / `general-deep`, compliance reading | `unsloth--Qwen3.6-35B-A3B-UD-MLX-4bit`, GGUF `UD-Q4_K_XL` at 96k and 128k | Long dual-document reads. |
| `auto-daily` | `NVIDIA-Nemotron-3.5-Lightning-30B-A3B` GGUF ctx32k. The oMLX Lightning checkpoint was removed 2026-12-04. | Daily seat. Not re-argued here; nothing in the window is a clean replacement. |
| Router | `gemma-4-E4B-it-OBLITERATED` Q4, ctx2k, `supports_tools: false` | Small classifier. No new open router beat it on a published routing bench in the sources opened. |
| Tool-heavy small seats | `granite4.1:8b` (Ollama; the mxfp8 alias is deliberately off) | Tool-call reliability, not a new 8B card. |
| Security specialist / council | `VulnLLM-R-7B-4bit`; `Foundation-Sec-8B-Reasoning` Q8 | No newer Foundation-Sec weight was found. The new artefact is a benchmark, not a model. |
| Inkling seats | `Inkling-2-Mini-oQ4e-mtp` and the abliterated twin | Already registered. The November card and the December CyberBench row are new evidence. |
| Small general | `Qwen3.5-9B-oQ4e-mtp`, `gemma-4-12B-it-oQ4e-mtp` | Cold-start screen, not a swap target without a card. |

## 1. Open-weight models (64 GB Apple Silicon, MLX or GGUF)

### Qwen4-35B-A3B — already the hunt seat

- **Dated:** weights and the Hugging Face launch post, 2026-12-04. [Welcome Qwen 4](https://huggingface.co/blog/qwen4), [model card](https://huggingface.co/Qwen/Qwen4-35B-A3B).
- **Shape:** multimodal MoE, about 35B main parameters, about 3.8B active, plus about 20.5B per-layer n-gram embeddings and a 2B MTP head (card: "35B with 3B activated, plus 20B n-gram embedding and 2B MTP"). Text, image, and video in. Native context 1,048,576. Apache-2.0.
- **Quants:** BF16 and FP8 from Qwen. GGUF Q4_K_M, Q6_K, Q8_0 at [ggml-org/Qwen4-35B-A3B-GGUF](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF). oMLX oQ builds, including [mlx-community/Qwen4-35B-A3B-oQ4e](https://huggingface.co/mlx-community/Qwen4-35B-A3B-oQ4e). The HF post says llama.cpp MTP (`--spec-type draft-mtp --spec-draft-n-max 3`) was **22% faster generation on an Apple M5 with the Q4 quant** (their measurement, 2026-12-04). mlx-lm language support was still "on its way"; PRs [#2140](https://github.com/ml-explore/mlx-lm/pull/2140) and [#2141](https://github.com/ml-explore/mlx-lm/pull/2141) were open on 2026-12-03 ([AI Engineering Digest, 2026-12-04](https://ai-eng-digest.astgl.ai/sections/mlx.html)). oMLX 0.8.5 (2026-12-04) runs it with Lightning MTP, image input, and PLE SSD offload, and requires trust-remote-code because the tokenizer ships as code.
- **Benches on the card's eval panel** (fetched 2026-12-05; the comparison chart is an image and is not transcribed here):
  - Terminal-Bench 4.1: **21.2**, cited to Artificial Analysis.
  - DeepSWE: **61.8**.
  - GPQA Diamond: **86.9**.
  - Physical engineering last exam: **24.8** (Codex 0.162.1, reasoning high, mean of 3, 29 dev tasks, community HF Jobs run) and **27.7** (Harbor terminus-2, 150-turn cap, no image, no MCP — the card says this is not the leaderboard protocol).
- **Cyber recipe, not a leaderboard:** the same HF post trains a LoRA with TRL GRPO to triage alerts and cite evidence. On **12** held-out CyberDefense Bench tasks the base passed **4/12**, the update-50 adapter **6/12**, and the update-100 adapter **3/12**. Training reward rose while the later checkpoint got worse. n=12 is a method demo.
- **Seat:** this checkpoint is already `security-reviewer` and `security-investigator`. The registry still says the Ollama Qwen4 tag is not pulled, so failover has no GGUF twin. Ollama **0.40.21** (2026-12-04) added the library model ([release index](https://releases.sh/ollama/ollama)). That is a fallback decision, not a new seat. A cross-seat question is whether it should challenge `auto-coding`'s Qwen3.8-27B or the Qwen3.6-35B-A3B reading seat. The card does not publish a SWE-bench Verified number in text.

### Inkling 2 Mini — already seated; the new card is the evidence

- **Dated:** Thinking Machines, 2026-11-20. [Introducing Inkling 2 Mini](https://thinkingmachines.ai/news/inkling-2-mini/), [card](https://huggingface.co/thinkingmachines/Inkling-2-Mini).
- **Shape:** looped MoE, 26.4B total, 3.4B active (middle layers run three times). Text and image. 1M context. Apache-2.0. Official checkpoint about 20 GB (NVFP4 + MXFP8). MLX 4-bit and oQ4e-mtp builds exist; Ollama library tag from 0.40.17 (Apple silicon in that release).
- **Vendor agentic table** (Thinking Machines, harness named on the card; comparison column is Qwen3.8-27B):

  | Bench | Inkling 2 Mini | Qwen3.8-27B |
  | --- | --- | --- |
  | SWE-bench Verified, bash only | 79.2% | 77.8% |
  | SWE-bench Pro v2 Hard, mini-swe-agent v2.4.6 | 77.9% | 73.8% |
  | SWE-bench Multilingual, bash only | 73.7% | 70.0% |
  | DeepSWE v1.1, mini-swe-agent v2.4.6 | 48.2% | 42.2% |
  | Terminal-Bench 2.1, pi v0.83.0 | 71.6% | 73.0% |
  | Terminal-Bench 4.0, mini-swe-agent | 5.6% | 5.6% |
  | BrowseComp, with compaction | 79.0% | 61.6% |
  | MCP Atlas (public) | 82.7% | 77.3% |

  Qwen still leads Terminal-Bench 2.1 on this table. The BrowseComp gap is the long-horizon, tool-using claim.
- **Independent of that table:** Vals, page dated 2026-12-03, [Inkling 2 Mini](https://www.vals.ai/models/thinkingmachines_inkling-2-mini). CyberBench v1.1 **74.58% ± 5.35**, rank 10 of 49. Vals Index 44.03% ± 1.19, rank 40 of 45. Terminal-Bench 4.0 on Vals **6.57% ± 2.30**. SWE-bench Multimodal **37.92% ± 2.22**. The vendor coding lead and the broad Vals rank are different instruments.
- **Seat it would challenge:** `auto-coding` (`Qwen3.8-27B-oQ4e-mtp`) on a coding-agent loop, and `security-investigator` (`Qwen4-35B-A3B`) on a defensive-investigation set. It is already on the general and security oMLX groups, so the trial is a hint swap, not a download.

Inkling 2 Small (Thinking Machines, early November, hundreds of billions of parameters, hundreds of GB) does not fit a 64 GB Mac. Ignored for seats.

### Ripple-65B Preview — the new coding challenger that can fit as weights

- **Dated:** Ricursive Intelligence card commit 2026-11-04. [ricursiveAI/Ripple-65B-Preview](https://huggingface.co/ricursiveAI/Ripple-65B-Preview). Apache-2.0. Dense 65B, 80 layers, 12T pretrain tokens, context up to 1,048,576. Text. DFlash2 draft ships beside it. llama.cpp architecture support merged as PR #31692 (community note on [AtomicChat GGUF](https://huggingface.co/AtomicChat/Ripple-65B-Preview-GGUF), 2026-11-18).
- **Size:** community GGUF [prithivMLmods](https://huggingface.co/prithivMLmods/Ripple-65B-Preview-GGUF) (card updated 2026-11-28): Q3_K_L 33.6 GB, **Q4_K_M 38.8 GB**, Q5_K_M 45.8 GB, Q8_0 68.8 GB. Q4 weights fit in 64 GB. KV for a long agent session on a dense 65B does not, unless the trial caps context. Q8 does not fit. MLX 4-bit was reported the same week by a secondary roundup ([Local AI this week, 2026-11-07](https://aiagents.org.uk/local-ai-this-week-6-november-2026/), MLX 4-bit 36.4 GB). That MLX size was not re-checked on the Hub in this pass.
- **Vendor scores** on the card (OpenCode unless noted; Terminus 2 for Pro v2 Hard and DeepSWE). The card says replication of agentic evals has been hard, and some comparison cells are their own runs:

  | Bench | Ripple-65B Preview |
  | --- | --- |
  | Terminal-Bench 2.1 (self-reported and Terminus 2) | 80.5 |
  | SWE-bench Verified | 76.5 |
  | SWE-bench Pro v1.0 | 61.42 |
  | SWE-bench Pro v2.0 Hard | 79.1 |

  On that same card, Reflection Beam 501B is higher on SWE-bench Verified (81.6). Ripple's claim is Terminal-Bench and Pro v2 Hard against much larger MoEs, not a sweep of every coding bench. NVFP4 (experimental, attention left in BF16) drops Terminal-Bench 2.1 from 80.5 to 76.0 on their table.
- **Seat:** Laguna-XS-2.1 and, if memory holds, `auto-coding`'s Qwen3.8-27B. Not the hunt seat. A 38.8 GB weight file plus the unified-memory guard is the first measurement, before any quality row.

### Arete-27B — not a capability challenger

- **Dated:** Nous Research, 2026-11-06. [NousResearch/Arete-27B](https://huggingface.co/NousResearch/Arete-27B). Apache-2.0. SFT of Qwen3.8-27B, no architecture change. Context 262,144. Community GGUF Q4 around 16.8–17.2 GB ([AtomicChat GGUF](https://huggingface.co/AtomicChat/Arete-27B-GGUF/blob/main/README.md); [oflight column, 2026-11-12](https://www.oflight.co.jp/en/columns/arete-27b-nous-research-qwen3-8-requirements-2026)). MLX builds exist, including a 2.5-bit text+MTP pack (NetProjects, checked 2026-11-19).
- **What moved:** their propaganda eval, thinking off, 803 prompts: fact mean 2.32 → 2.98, any-propaganda 22% → 0.9%. Hermes Bench 65.77% → 65.60%. Terminal-Bench 2.1 on **their** harness 67% → 70%, which is not the 73.0 they quote as Qwen's official number ([MarkTechPost, 2026-11-07](https://www.marktechpost.com/2026/11/07/nous-research-arete-27b-qwen3-8-27b-propaganda-fine-tune/)). The AtomicChat card says the released Arete checkpoint **drops the base MTP head**.
- **Seat:** do not put it on `auto-coding` or the hunt seat for quality. It is a values SFT with flat general scores. Ignore unless a refusal incident names Qwen3.8-27B.

### What was looked at and does not get a trial line

- **MiMo V2.6**, 9B, MIT, vision, 256k, in Ollama 0.40.15 (2026-11-03) per the [7 Nov local roundup](https://aiagents.org.uk/local-ai-this-week-6-november-2026/). Distilled from Qwen3.5-9B. Would sit next to `Qwen3.5-9B-oQ4e-mtp` and `omnicoder2:9b`. No agentic number was opened from its card in this pass, so it is not shortlisted.
- **LFM3-1.7B**, about 1 GB at 4-bit, 256k, in Ollama 0.40.12 (2026-10-27), same roundup. A router-sized model. No tool or classification score was opened. Not a replacement for the E4B router on this evidence.
- **Olmicro**, Allen AI, 2026-11-30, five fully open bases from 275M to 2.7B ([HF blog](https://huggingface.co/blog/allenai/olmicro)). A training-research release. No tool-use number. Ignore for seats.
- **SecLLM-3.6-27B**, NSFOCUS, 2026-10-14: CyberGym Level 1 **91.31%** vs a 54.51% Qwen3.8-27B base, their framework ([NSFOCUS](https://nsfocusglobal.com/nsfocus-secllm-model-on-cybergym-technical-report/)). Open weights were not confirmed. Ignore until a Hub repo and a licence exist.
- **Too big for 64 GB:** Inkling 2 Small; Kimi K3.1 Pro; Mistral Large 4 (weights 2026-10-29, MoE with a hosted-API licence condition — [Nov local roundup](https://llmcheck.net/blog/state-of-open-source-local-llms-november-2026/)); DeepSeek-V4.1 Flash coder GGUF whose smallest listed pack is 72 GB (same 7 Nov note); Hy4-Flash, whose oMLX note puts the Engram tables at 124.7 GiB before SSD offload (still 87.7 GiB after). Nex-N2.6 (2026-11-10, about 328 GB, Apache-2.0, vendor OSWorld 83.0) is a server model ([CSuite roundup](https://csuite.so/blog/ai-models-roundup-november-2026)).
- **Qwen4-Max** stayed API-only through late November ([Tokenstead, 2026-11-27](https://tokenstead.ai/guides/qwen4-open-weights-retreat)). The 35B-A3B drop on 4 Dec is the open piece. A 27B dense Qwen4 was not on the Hub in the sources checked.

## 2. Engines and harnesses

### oMLX (jundot/omlx) — this is the engine the seats run

Vendor speeds below are Jun Kim's release notes, measured on M3/M5 machines, not on this host.

| Version | Date | What changed for a seated model |
| --- | --- | --- |
| 0.7.4 dev | 2026-11-04 | Prefill Accelerator (a second Mac or an NVIDIA box runs early layers). Parallel tool results stay in call order, which the note says stopped Qwen pairing a result with the wrong call. [post](https://x.com/jundotkim/status/2117923876642656592) |
| 0.8.0 | 2026-11-18 | Prefill Accelerator in the stable line. oQh quants. [release](https://github.com/jundot/omlx/releases) |
| 0.8.2 | 2026-11-21 | LoRA harness adapters, including Qwen3.8-27B opencode and pi, on oQ and Lightning MTP. |
| 0.8.3 | 2026-11-22 | Inkling 2 Mini: prefill +21% at 4K and decode +13% on M5 Max (oQ4e, MTP on). Copy-from-context drafts up to 15 tokens (file rewrite 62.7 → 158.5 tok/s on M3 Ultra, their run). KV at 98k about 18 → 3 GB. Hy4 SSD N-gram offload. Claude Code WebSearch against a local model. [post](https://x.com/jundotkim/status/2124570194458935779) |
| 0.8.4 | 2026-11-26 | Inkling prefill +54% at 16K and up to +124% at 128K vs 0.8.3; sampling decode +42% at 4K and 2× at 128K (M5 Ultra, their run). Lightning MTP during concurrent decode. **LoopCD** for Inkling (no extra model; ARC-Challenge 69.62% → 71.93%, HumanEval 152 → 155 of 164; off by default; 9–13% decode cost). Experts can stay on SSD: oQ4e 17.0 → 10.2 GB. [post](https://x.com/jundotkim/status/2125956304976114170) |
| 0.8.5 | 2026-12-04 | **Qwen4**, with MTP, image input, INT8 activation prefill, and the Prefill Accelerator. Trust-remote-code required. Qwen3.6 and Qwen3.8 decode up to about 20% faster with MTP or DFlash when sampling, especially on M5. Inkling KV can be affine8: four ~245K sessions on a 64 GB Mac peak **41.4 GB instead of 57.1 GB** and finish. [notes](https://newreleases.io/project/github/jundot/omlx/release/v0.8.5) |

Pain this lines up with: tool-result order (0.7.4), speculative decode on the coding seat (0.8.5), prefill (Accelerator, only if a second machine exists), KV size on the 128k–256k seats (0.8.3 / 0.8.5). The Qwen4 seat's `trust_remote_code` and PLE SSD offload are already the settings this release expects.

### Ollama 0.40.12–0.40.21

From the [release index](https://releases.sh/ollama/ollama) and the [0.40.7 notes](https://rwatcher.yadoc.fr/components/3efe10e0-9fd5-436f-a6f5-361b8dec5119/f432876b-f997-401f-a629-be5fdd6ae677), checked 2026-12-05:

- **0.40.17** (index): Inkling 2 Mini on Apple silicon; concurrent requests on Apple silicon; Claude Code deferred MCP tool loading.
- **0.40.16-rc**: MLX runner speculative-decoding preview.
- **0.40.7** notes (the watcher still labels a later changelog with this number; treat the bullets, not the version label, as the claim): more draft models because llama-server infers draft type; Responses streaming no longer emits client tool calls before open reasoning items; `ollama show` reports renderer, parser, and template source.
- **0.40.21, 2026-12-04:** Qwen4-35B-A3B in the library; llama.cpp bumped to **b12973**.
- **Tool-call footgun, still open as a class:** GitHub issue [ollama#19524](https://github.com/ollama/ollama/issues/19524) (2026-11-04). On 0.40.13, Qwen3 native tool calls failed until `OLLAMA_GO_TEMPLATE=false`. A maintainer traced one failure to the model naming a tool that was not in the schema, which Ollama then dropped. Relevant to any Qwen GGUF fallback.

### llama.cpp 1.0.0 and 1.1.0

- **1.0.0, 2026-11-13.** Major version now means an API break. FP8 KV cache (`-ctk` / `-ctv f8_e4m3`), host MoE expert cache, NextN speculative API moved into the public header. [Agentic Weekly, 2026-11-13](https://theagenticweekly.com/news/llama-cpp-ggml-1-0-0-semver-api-security), matching the FP8 merge write-up of PR #28392 on 2026-11-11 ([Emergent Mind](https://emergent.sh/news/llama-cpp-merges-fp8-kv-cache-long-context)). FP8 KV is the long-context memory lever on the GGUF side. Quality loss on Portal's Q4 seats was not in these notes.
- **1.1.0, 2026-11-26.** Inkling 2 (base, Mini, DSpark). DFlash split into `draft-dflash`, `draft-dflash2`, `draft-dspark`, `draft-lilicorr`. Quantiser flags `--target-bpw` and `--target-size`. `llama-server` accepts a named `tool_choice` for the automatic parser and Qwen3-Coder; before that, a named choice was silently treated as `auto` ([On The Wire, 2026-11-27](https://onthewire.ai/article/llama-cpp-v1-1-0-adds-inkling-2-tts-models-and-size-target-quantisation-and-depr)). Qwen4 itself is in the 2026-12-04 llama.cpp line the HF post documents, which matches Ollama's b12973 bump the same day.

### mlx-lm

No mlx-lm release since **v0.32.2 (2026-10-16)** in the [2026-12-04 digest](https://ai-eng-digest.astgl.ai/sections/mlx.html). MLX core's last noted release there is v0.32.5 (2026-11-25). Qwen4 MoE and image input were open PRs on 2026-12-03, not a release. mlx-vlm **0.8.3** (2026-12-04) added Qwen4 checkpoint loading and n-gram residency, plus Molmo 3 and MiniCPM5. Day-to-day Qwen4 on a Mac is oMLX or llama.cpp/Ollama, not `mlx_lm.generate`, until those PRs land.

### Splash (incoai)

Apple-silicon engine. The coding seat's DFlash2 path is the overlap. All figures are their release notes unless a second source is named.

| Version | Date | Change |
| --- | --- | --- |
| 1.6.0 | 2026-11-06 | Stalls under a memory cap cut from 300–406 s to 0.92 s on one M5 Max Flash-Next run. A tool call with no function name is returned as text instead of dropped. [1.6.0](https://newreleases.io/project/github/incoai/splash/release/1.6.0) |
| 1.7.0 | 2026-11-17 | One-pass draft-tree verify. Claims **1.46× median decode** on recorded pi and Codex sessions, Qwen3.8-27B, 64 GB M5 Pro, vs a 1.6.2 dev build. INT8 recurrent state 152.6 → 46.9 MiB. [1.7.0](https://newreleases.io/project/github/incoai/splash/release/1.7.0) |
| 1.7.2 | 2026-11-24 | Inkling 2 Mini + DFlash2. Prompt cache reused when cwd or git status changes. [1.7.2](https://newreleases.io/project/github/incoai/splash/release/1.7.2) |
| 1.7.3 | 2026-11-25 | Inkling vision. On a 36 GB M5 Max, Inkling UD-Q4_K_M reached 261k tokens in a chat that previously died at 101k. [1.7.3](https://newreleases.io/project/github/incoai/splash/release/1.7.3) |
| 1.7.4 | 2026-11-28 | Sliding-window KV released when unused. Two Inkling chats on a 24 GB machine went from ~90k to ~160k. [1.7.4](https://newreleases.io/project/github/incoai/splash/release/1.7.4) |
| 1.7.5 | 2026-12-02 | A well-formed call to an **unknown** tool no longer kills the turn. Streamed JSON tool arguments kept. Inkling and Flint can take tools added mid-conversation without dropping the prefix cache. Idle release frees the prefix cache. [1.7.5](https://newreleases.io/project/github/incoai/splash/release/1.7.5) |

Independent check, not a Portal run: a Japanese lab note (2026-11-21) replayed Qwen3.8-27B UD-Q4_K_M with the official DFlash2 draft on a 64 GB M5 Max and measured **147.1 → 157.7 tok/s (about 1.07×)** from Splash 1.6.1 to 1.7.0, while the 152.6 → 46.9 MiB state size matched the release note ([note.com](https://note.com/localai_jissoku/n/nd66295f8c9db)). The 1.46× claim and the 1.07× measurement are different workloads. A trial has to use Portal's own sessions.

### Coding harnesses

- **OpenCode 2.4.5, 2026-12-04.** An MCP server that drops stays in the tool list and reconnects on the next call. 2.4.3 (2026-11-29): `read` returns whole lines, `grep` caps at 50 KB, `edit` replaces all matches in one pass. 2.3.0 (2026-11-13): subagents run in the background by default. [changelog](https://opencode.ai/changelog). The seated `:opencode` LoRA was trained for an earlier harness. A harness bump and a LoRA are separate trials.
- **Pi 1.5.0, 2026-11-02:** large tool calls parsed incrementally. **1.7.0, 2026-11-27:** terminal session resume. **1.8.0, 2026-12-03:** MCP revision 2026-07-28 for servers that reject `initialize`. [changelog](https://pi.dev/changelog/releases/1.5.0) and the [December digest](https://www.gradually.ai/changelogs/pi/). Inkling's Terminal-Bench 2.1 number is specifically pi v0.83.0, so a newer pi is not that score.
- **Codex CLI.** Through November, `codex exec` loads project MCP config only in a trusted project (0.169.0, 2026-11-13). Local MCP servers with a cached tool list start on first use (2026-11-24). 0.174.0 is dated 2026-12-04. [Builder.io, 2026-12-03](https://www.builder.io/blog/codex-updates), [AgentVera table](https://agentvera.dev/en/agent-changelog/).
- **Harness adapters on Inkling, new since the Qwen3.8 ones already registered:** `harness-hub` Inkling-2-Mini-pi-adapted (MLX and GGUF, 2026-11-30) and Inkling-2-Mini-hermes-adapted (GGUF, 2026-12-02), listed by [NetProjects](https://netprojects.com/ai) as of 2026-11-24 with later rows. These are the direct analogue of the seated `Qwen3.8-27B-oQ4e-mtp:opencode` and `:pi` profiles.

## 3. Nearby open-source projects

| Project | Dated | What it does that this platform does not | Call |
| --- | --- | --- | --- |
| [Sec-ACE](https://blogs.cisco.com/ai/cisco-foundation-ai-sec-ace-measuring-cybersecurity-agents) (Cisco Foundation AI) | Announced 2026-12-02. Leaderboard snapshot 2026-11-10. 1,294 challenges, four families (CTF, live exploitation, defensive investigation, remediation). Harness: [github.com/cisco-foundation-ai/Sec-ACE](https://github.com/cisco-foundation-ai/Sec-ACE). | A public, multi-family agent exam with a private holdout. Their snapshot: no model leads every family. GPT-6 Cyber leads CTF 78.9% and exploitation 86.9%. Claude Opus 5.5 leads defense 76.6%. Claude Fable 5.1 leads remediation 74.7%. NeoTeo (2026-12-02), citing Cisco, adds that no model answered more than **64.3%** of the Windows-telemetry threat-hunting questions. | **Borrow the defensive-investigation slice** as an instrument for `security-investigator` vs Inkling vs Foundation-Sec-8B. Do not adopt offensive families into the product. Do not treat closed-model scores as a bar. |
| [Vigil](https://github.com/topics/ai-soc) (Vigil-SOC/vigil) | Topic index updated 2026-11-30. Apache-2.0. | Agents triage and hunt over MCP against your own model. An append-only ledger. Later runs can recall earlier verdicts. Outside action waits for a person. | **Borrow the ledger and the recall.** The hunt already keeps cases and a three-challenger review. A durable "what we ruled last time, and why" store is the missing piece, if it is not already the case record. Do not adopt the daemon. |
| [SOC-Sentinel-Splunk](https://github.com/3sk1nt4n/SOC-Sentinel-Splunk/) | Splunk Agentic Ops Hackathon 2026. | Claude investigates through the Splunk MCP app; a deterministic three-layer check rejects a finding that is not in the returned rows. | **Borrow the check.** A challenger vote should not count unless each cited event id is in rows the tool returned. Ignore the Claude loop and the Splunkbase MCP app; this platform already queries Splunk itself. |
| [AiSOC](https://mech.app/articles/aisoc-how-an-open-source-ai-security-operations-center-audits-every-agent-decision/) | Write-up 2026-11-01. MIT, the article's stars figure was 6,106. | Every prompt, tool call, and state transition in a replayable ledger. Response actions wait for a person. | Same idea as Vigil. One ledger design, not two products. |
| [agentic-soc](https://github.com/Ed-Marcavage/agentic-soc) | Readme current as of 2026-11-15, built from reports 2026-10-21 to 2026-11-13. | Four skills for a coding agent: three review code for weaknesses used by autonomous pentest harnesses, one reads logs for those harnesses. Each check names a report. | **Borrow the dated-report habit** for hunt priors. Do not import the skills; they target Claude Code. |
| IMA ([glama](https://glama.ai/mcp/servers/shiwani42/Mike), repo update 2026-11-06) | Analyst close-reasons clustered with Foundation-Sec-1.1-8B into a Splunk KV knowledge store, then an MCP. | Institutional memory of dispositions. | **Ignore for now.** Useful only after real analyst dispositions exist to cluster. Foundation-Sec-8B-Reasoning is already the council model. |
| Open WebUI 0.13.0–0.13.5 | 2026-11-02 to 2026-11-25. [changelog](https://raw.githubusercontent.com/open-webui/open-webui/main/CHANGELOG.md), [release table](https://releasealert.dev/github/open-webui/open-webui). | 0.13.1: coding agents appear as models via Open Terminal; tool-round prompts stop rewriting the cached prefix; an optional review model can allow a tool call. 0.13.4: Tether brings a user's own Ollama, MCP, and terminal in without publishing addresses. 0.13.0: MCP apps render in a sandbox and each follow-up tool call waits for a confirm. 0.13.5: folder workspaces and `AGENTS.md` / `CLAUDE.md` as project instructions. | **Borrow two ideas, do not fork.** (1) Keep the tool-loop prefix stable so the engine cache hits. (2) A small review model in front of a tool call is the E4B router's shape, and it is off by default upstream for a reason. An Open WebUI version bump is an operator change. Upstream CVEs through 0.11.x (terminal proxy, ReDoS in knowledge grep, redirect SSRF) are fixed in 0.11.4 / 0.11.1 ([release alert CVE table](https://releasealert.dev/github/open-webui/open-webui/cves)); confirm the running image is past those if it is not already. |
| Splunk SecOps on AWS | Beta announced 2026-11-30 at re:Invent. [CISO Marketplace, 2026-12-03](https://cisomarketplace.com/blog/cisco-aws-launch-splunk-secops-agentic-soc-re-invent). | Lead agent plus triage, investigation, and response agents, on Bedrock, human keeps the decision. GA aimed at 2027. | **Ignore the product** (cloud, not local). The shape matches the existing reviewer / investigator / challenger split. Not a reason to add agents. |
| TRIDENT-AI, Find Evil, HexStrike, ARTEX | Hackathon demos and offensive agent frameworks. FBI FLASH on ARTEX dated 2026-11-13, summarised by [Wingback, 2026-11-26](https://www.wingback.ai/blog/open-source-ai-offensive-security-tools/). | Extra agent swarms and offensive tool MCPs. | **Ignore.** Offensive frameworks are not enhancements to a read-only hunter. |

No new MCP server in this pass is worth adopting as code. The Splunk MCP app (Splunkbase 7931) is how the hackathon agents reach Splunk. This platform already has its own read path.

## 4. Methods worth a trial

1. **Score hunts on a public defensive set, with a holdout.** Sec-ACE's defensive family is the first open set in this window that is about investigation rather than CTF trivia. The published ceiling on the Windows telemetry questions (64.3%, secondary report of Cisco's figure) means a local 35B will not "win" the board. The decision it informs is whether Qwen4, Inkling 2 Mini, and Foundation-Sec-8B-Reasoning order the same way on that slice as they do on the in-house hunt. Rulings from the offensive families stay out.

2. **A cited row must exist before a challenger counts.** SOC-Sentinel's three-layer check and the HF alert-triage reward (label plus citation, else zero) are the same rule. The HF run also shows a rising training reward with a worse held-out checkpoint (4/12 → 6/12 → 3/12). Do not train a LoRA on that curve. Do check, in the existing three-challenger review, that every event id the model names was in the tool result.

3. **Compact before you retrieve again.** Inkling's BrowseComp number is 79.0% **with compaction** against Qwen3.8-27B at 61.6% (vendor, 2026-11-20). That is the long-context retrieval claim, and it is harness-dependent. A trial is a summarising step in the investigator loop when the transcript approaches the window, judged on the same cases with compaction off. It is not a reason to raise `context_limit` further. The card's own Terminal-Bench 4.0 score of 5.6% is the warning that a new harness version can wipe an agentic lead.

4. **Quantise the KV cache on the seats that already need 96k–256k.** Three independent engine mechanisms landed in this window: llama.cpp FP8 KV (2026-11-11/13), oMLX affine8 on Inkling (0.8.5: 57.1 → 41.4 GB peak for four long sessions on a 64 GB Mac, their run), Splash INT8 recurrent state (152.6 → 46.9 MiB, reproduced by the third-party note). The reading seat (`Qwen3.6-35B-A3B` at 128k) and the hunt seat (262144 declared) are the ones that pay for KV. Quality has to be re-read on a real document, not assumed from the engine note.

5. **Do not add a debate round.** Sec-ACE's family split (offense, defense, and remediation led by three different labs) is evidence that a second general model in the same session is not a verifier. The existing design — fresh sessions, each ruling only on rows it read — matches that. The missing piece is the deterministic citation check, not another model.

6. **LoopCD is a switch, not a project.** oMLX 0.8.4, Inkling only, off by default, no extra weights, a few points on ARC-Challenge and HumanEval, 9–13% slower decode (vendor). Worth one on/off pass on an Inkling seat. Not a hunt-seat change.

## 5. Ranked shortlist

Ten trials, most useful first. Each one is a decision the live system can settle. None of these is a seat change by itself.

1. **Move the host oMLX to 0.8.5 and re-read the seated Qwen4 and Qwen3.8 paths.** Informs whether `security-investigator` and `auto-coding` keep their speed and their tool calls after the Qwen4 kernels and the Qwen3.6/3.8 MTP-DFlash sampler change. Failure: tool calls that parsed on the current build come back as text, or a long hunt OOMs where it previously finished.

2. **Register the Ollama Qwen4 library tag from 0.40.21 as the GGUF fallback for `Qwen4-35B-A3B-oQ4e-mtp`.** Informs the open hole on `security-reviewer` / `security-investigator`: today an oMLX failure has no twin. Failure: the tag's context is under 262144, tool calls do not parse, or `trust_remote_code` behaviour differs. Do not point the seat at a smaller window.

3. **A/B Inkling 2 Mini against `Qwen3.8-27B-oQ4e-mtp` on the existing coding-agent instrument.** Informs `auto-coding`. The hypothesis is the 2026-11-20 vendor table (Inkling ahead on SWE-bench variants, behind on Terminal-Bench 2.1). Both checkpoints are already local. Failure: the live loop disagrees with the table, in which case the incumbent stays.

4. **Memory-first look at Ripple-65B Preview Q4_K_M (38.8 GB), then a short-context coding A/B against Laguna-XS-2.1 and Qwen3.8-27B.** Informs the Laguna variant and, only if memory holds, `auto-coding`. Failure: it does not load under the memory guard, or quality does not beat Laguna on the same instrument. Vendor Terminal-Bench 80.5 is not the instrument.

5. **Run the public Sec-ACE defensive-investigation questions through `security-investigator` (Qwen4), Inkling 2 Mini, and Foundation-Sec-8B-Reasoning.** Informs whether the hunt seat and the council specialist are ordered correctly. Keep the offensive tasks out. Failure: the harness needs network or a live target. Those items are skipped, not proxied.

6. **Turn on KV quantisation for one long seat and re-read a real 128k document.** oMLX affine8 where the build supports it, or llama.cpp/Ollama FP8 KV on the Qwen3.6-35B-A3B GGUF fallback. Informs `compliance-reading` / `general-deep` residency on 64 GB. Failure: the needle or the citation at the end of the document moves.

7. **Make a challenger vote depend on cited ids that appear in the tool result.** Informs `investigation_challenge` on `security-reviewer`. This is the SOC-Sentinel / HF-verifier rule applied to the review that already exists. Failure: true cases lose because the model cites a span the tool named differently. Fix the matcher, do not drop the check.

8. **One compaction step in the investigator when the transcript gets long, on the same cases with it off.** Informs long hunts on `security-investigator`. The hypothesis is Inkling's BrowseComp gap, which used compaction. Failure: compacted runs drop a cited event the full transcript kept. Then compaction stays off.

9. **Compare the new Inkling pi/hermes adapters with the seated Qwen3.8 `:opencode` and `:pi` LoRAs on one harness each.** Informs the harness profiles on `omlx-coding` / `omlx-general`. Failure: the adapter was trained for a harness build the operator is not running (OpenCode 2.4 and Pi 1.8 moved in this window). Match the harness version before reading a score.

10. **LoopCD on, one Inkling seat, off is the control.** Informs whether the 0.8.4 experimental switch is worth its 9–13% decode on the seats that already run Inkling 2 Mini. Failure: the quality set does not move. Leave it off.

## Sources not used as proof

- Scores that appear only inside a screenshot on the Qwen4 card were not typed out.
- Secondary roundups (llmcheck, Tokenstead, local-AI weeklies, NetProjects' port list) were used for dates and file sizes when the primary page was also opened, and labelled when they were the only source.
- No claim about tokens per second on this Mac. Engine numbers are the publisher's hardware.

## Shortlist item 3 — A/B trial spec and record (2026-12-06)

This section is the run's governing record for item 3: the seat decision, the code walk, the
exact commands, and (to be filled by the live run) the numbers. Per
`docs/MODEL_SEAT_PROCESS.md` — no vendor number is ever the verdict; the trial settles with a
live receipt through Open WebUI → Pipeline → engine.

### Seat decision (seat-process rule 1)

| Field | Value |
| --- | --- |
| Seat | `auto-coding` (config/portal.yaml, module coding) |
| Incumbent | `Qwen3.8-27B-oQ4e-mtp` (oMLX) — seated as hint `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k`, shadowed onto the oMLX checkpoint by the priority-10 `omlx-coding` aliases (config/backends.yaml:781–786) |
| Candidate | `Inkling-2-Mini-oQ4e-mtp` (oMLX, registered in `omlx-general`, config/backends.yaml:894–915) |
| Action if the candidate wins | Seat-process rule 7: candidate goes live in the seat for a 2–3 day real-use trial, then kept or reverted by one config edit. Not a direct swap. |
| Default if unproven | Incumbent stays (rule 9) |
| Budget | canary 2 rows → screen 24 rows (12 screen tasks × 2 arms × 1 draw) → confirm 36 tasks × 2 arms × 3 repeats, curtailable against a complete incumbent (`--no-curtail` off) |
| Hypothesis (vendor, 2026-11-20 card — a hypothesis, not evidence) | The table in §1 above: Inkling ahead on SWE-bench variants (79.2 vs 77.8 SV, 77.9 vs 73.8 Pro v2 Hard, 48.2 vs 42.2 DeepSWE), behind on Terminal-Bench 2.1 (71.6 vs 73.0). The live loop disagrees → the incumbent stays. |

Both checkpoints are already local (Inkling oMLX 15.7 GiB incl. DSpark draft; live-probed on
Ollama 2026-11-22 per config/model_card_expectations.yaml `inkling-2-mini`). The trial is a
hint swap, not a download.

### Code walk (pipeline first, then the instrument)

**Routing.** `config/backends.yaml` `workspace_routing` maps `auto-coding: [coding, general]`
(:1239). `BackendRegistry.get_backend_candidates` walks groups in that order, priority
descending. The incumbent hint resolves through `omlx-coding` (priority 10, :770) via the
GGUF→oMLX alias; the candidate tag `Inkling-2-Mini-oQ4e-mtp` is registered in `omlx-general`
(priority 10, group general), the second group of the same ladder — so **both arms resolve on
the seated ladder with zero config change**. Verified offline (config parse only, no network)
with the campaign's own resolver on 2026-12-06:

```
'hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k' -> backend=omlx-coding resolved=Qwen3.8-27B-oQ4e-mtp
'Inkling-2-Mini-oQ4e-mtp' -> backend=omlx-general resolved=Inkling-2-Mini-oQ4e-mtp
```

`tests/wfe/campaign.py::seat_primary` reports this resolution per arm before any row runs.

**Fallback.** Ollama fallback `inkling-2-mini:ctx256k` is registered in `ollama-general`
(backends.yaml:95–100) but deliberately NOT aliased in `omlx-general`, and the only
`Inkling-2-Mini-oQ4e-mtp → inkling-2-mini:ctx256k` alias lives in `ollama-reasoning`
(:541–543), a group outside this ladder. Consequence: the challenger arm has **no live
failover path on this lane** — if oMLX hiccups mid-arm the rows fail honestly instead of
tainting, and `campaign.py::served_mismatch` voids any row where a turn served off-seat
either way. This is a validity feature, not a defect to fix for the trial.

**Engines / load guard.** Both arms swap on one oMLX host. `omlx-general`'s Inkling
registration carries engine-side settings the incumbent does not have: `mtp_enabled`,
`max_context_window: 262144`, `turboquant_kv_enabled` (affine8, from the 2026-12-05 KV A/B
noted in that registration), and `chat_template_kwargs: reasoning_effort: high`;
`omlx-coding`'s Qwen3.8 entry carries `reasoning_effort_default: medium`
(P5-OMLX-QWEN38-MTP-001 parity tier). These are recorded registration facts, read as
confounds below — not changed for the trial. Cold loads are serialised and refused with 507
by the host-wide guard (`portal/platform/inference/load_guard.py`);
`scripts/wfe_campaign.sh` checks engine health between arms, and arm-at-a-time processes keep
one model's failure from poisoning the other (`tests/wfe/campaign.py` header).

**The instrument (module).** `tests/wfe/suites/coding_production.jsonl` — auto-coding's
production suite: 36 tasks (12 marked screen) built by
`tests/wfe/suites/build_coding_production.py`; kinds implement (12) / fix (10) / refactor (6)
/ read (8); each task seeds a small repo in the row's sandbox (`tool_mode: sandbox`:
file_read / file_write / pytest_run); gold is hidden pytest the model never sees
(`tests/wfe/graded/cp_*`, expected values computed from reference solutions). Grading is test
outcomes, exactly what docs/design/CORE_SET_MEMORY_ARCHITECTURE_20261126.md demands for this
seat ("real repo repairs with test outcomes; a general chat/tool win is not coding evidence").
Precedent: this suite is what seated the incumbent — `realuse_s5s7s10_20261030b` 15/16 vs
Qwen3-Coder 5/16 — and `tests/wfe/plans/auto_coding_next_screen_20261019.yaml` ran the same
lane shape (incumbent + two challengers incl. `Qwen3.8-27B-oQ4e-mtp` itself).

**Sampling parity.** The seat block (config/portal.yaml auto-coding) pins the incumbent's
card sampling: T=1.0, top_p=0.95, top_k=20, think true (pinned from the 15/16 run). The
challenger arm gets card sampling automatically: `campaign.py::_with_card_sampling` →
`portal/platform/inference/model_cards.py::card_sampling` → config/model_card_expectations.yaml
`inkling-2-mini` `recommended_sampling {temperature: 1.0, top_p: 0.95}`. Both arms therefore
run T=1.0/p=0.95; `tests/wfe/settings_audit.py` reports per-row sampling so any drift is
visible.

**Changes to `portal/` code required by this trial: none.** The only artifact is the plan
file below (tests/wfe/plans/). No seat, model, routing, or effort change — the trial is a
hint swap through the seated ladder.

### Outside findings (2026-12-06 web search) — tied to files, or stated to change nothing

1. **HF `thinkingmachines/Inkling-2-Mini` discussion #64 (2026-11-27): the model writes tool
   calls as XML text in content and reopens/loops thinking, reported on three engines
   (vLLM/squid/Basalt); worst at t=0, better at t≥0.6; `tool_choice=required` rescues it.**
   Prediction for this trial: the candidate's failures should concentrate as never-dispatched
   sandbox calls (row fails with no `pytest_run`/`file_read` in audited_tool_calls), visible
   in the arm's `.debug.jsonl` and classified MODEL (not SETUP) by the canary. Ties to:
   nothing to change — the served path is oMLX, whose parser already speaks Inkling's channel
   protocol (`inkling2_loop`, per the `omlx-general` registration comment) and whose
   registration was tool-probed; the trial measures the Portal path as served, which is the
   point.
2. **DEV Community (2026-12-03, D. Poccia): `Inkling-2-Mini-pi-adapted` (harness-hub) lifts
   correct parallel tool calls from ~1/3 to ~9/10 behind Pi.** Changes nothing here: that
   adapter is not registered anywhere in this repo (no config/backends.yaml entry); trialling
   it is shortlist item 9, explicitly out of scope for this trial.
3. **Unsloth GGUF line checkpoint 12 (2026-12-02, faster prefill/decode, bit-identical
   output) and the OpenBeast "Derisked" note (lenient server parsing can rescue text-written
   calls, which "can only help Inkling against Qwen3.8").** Changes nothing: cp12 is
   GGUF-side (the Ollama fallback build, not an arm); the lenient-parsing caution is an
   interpretation rule — count a tool call only as the pipeline recorded it (`served` plus
   structured `tool_calls`), never from the text of a reply.
4. No revision of the registered checkpoint (`mlx-community/Inkling-2-Mini-oQ4e-mtp`) was
   found after 2026-12-05. No file changes from outside findings.

### Protocol — what the orchestrator runs

Plan file to drop in as `tests/wfe/plans/inkling2mini_autocoding_ab_20261206.yaml`:

```yaml
# A/B (this doc, item 3): seated auto-coding Qwen3.8-27B vs Inkling-2-Mini-oQ4e-mtp on the
# production coding suite. Zero config change: both tags resolve on auto-coding's routing
# ladder [coding, general] — see item 3 section above.
workloads:
  auto-coding:
    tool_mode: sandbox
    home: coding_production
    discovery: []
    arms:
      incumbent: hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k
      challengers:
        - Inkling-2-Mini-oQ4e-mtp
```

Commands (house-standard drivers; resume-safe; `--engine pipeline` needs no env):

```bash
# 0. Setup proof (seat-process rule 3): one row per arm, classified SETUP vs MODEL;
#    exit 0 only when no row is SETUP and every arm froze and served its own identity.
./scripts/wfe_campaign.sh inkling2mini_autocoding_20261206 \
    --plan tests/wfe/plans/inkling2mini_autocoding_ab_20261206.yaml \
    --tier screen --engine pipeline --canary

# 1. Screen: 12 screen tasks x 2 arms x 1 draw (screen always runs 1).
./scripts/wfe_campaign.sh inkling2mini_autocoding_20261206 \
    --plan tests/wfe/plans/inkling2mini_autocoding_ab_20261206.yaml \
    --tier screen --engine pipeline

# 2. Advance the screen winners, or proceed straight to confirm:
#    uv run python -m tests.wfe.report --campaign inkling2mini_autocoding_20261206 \
#        --screen-out tests/wfe/plans/advance_inkling2mini_20261206.yaml
# 3. Confirm: every task x 3 repeats per arm (DEFAULT_REPEATS=3), curtailable.
./scripts/wfe_campaign.sh inkling2mini_autocoding_20261206 \
    --plan tests/wfe/plans/inkling2mini_autocoding_ab_20261206.yaml \
    --tier confirm --engine pipeline [--advance tests/wfe/plans/advance_inkling2mini_20261206.yaml]

# 4. Optional blind judge on the paired rows (reported, not gated):
#    WFE_JUDGE_MODEL=<judge id> appended to the confirm invocation with --judge
```

Reading the receipt:

- Final line `CAMPAIGN inkling2mini_autocoding_20261206: complete (…) rows done/total`,
  exit 0. Non-zero: 5 arm stopped (instrument drift / seat loss), 10 nothing measured,
  4 gate refusal — treat as invalid, not as a model result.
- Rows and report under
  `${PORTAL_DATA_ROOT}/tests/wfe/results/campaigns/inkling2mini_autocoding_20261206/`
  (repo `tests/wfe/results/` holds nothing — pre-commit path rule).
- Per row: served identity (`served.model` must equal the seat's primary for every model
  turn; `served_mismatch` text `pipeline served … seat is …` voids the row), per-kind pass
  counts from the hidden pytest, tokens/timing from the debug jsonl.
- Known-result reproduction (rule 4): the incumbent arm is the same lane and block that
  produced 15/16 on the real-use instrument; a screen arm far below its prior is a setup
  smell before it is a model fact.

### Results — PENDING the live run (not filled offline)

Intentionally empty. The worker lane does not run the live system
(`coding_task/WORKER_CONTRACT.md` §0); the orchestrator owns the live proof. When the run
completes, record here: canary verdict (SETUP/MODEL per arm), screen and confirm per-arm pass
counts per kind (implement/fix/refactor/read) on the same tasks, served-identity cleanliness,
tokens/s per row, and the judge rows if `--judge` ran. A vendor number copied from the
2026-11-20 card is not a result and must not appear in this section as one.

Decision rule: candidate wins → rule-7 2–3 day real-use trial in the seat (one config edit,
operator); unproven or incumbent wins → incumbent stays, ledger row closes.
