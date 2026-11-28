# Music seat: small tool-capable model sweep (2026-11-28)

Open-web sweep for a driver that can sit beside ACE-Step 1.5 XL-Turbo and MiniMax-Music3. This file is a source audit. It is not a live A/B, and no model was pulled.

Seat under review: `auto-audio::music` → `lfm2.5:8b-ctx16k`. Commit `8c6f0ff59` records `s4-auto-audio-music-continuity` as `MODEL_QUALITY_GAP`: the pipeline path was clean, and the model dropped turn-1 context on turn 2. The budget in `config/portal.yaml` (music workspace) is **≤ 6.5 GB at Q4/4-bit with 16K–32K context**, because the driver shares Apple Silicon unified memory with ACE-Step (~16 GB) and the MiniMax 8-bit fallback (~22 GB).

Runtimes this audit is written against: **Ollama 0.40.18** and **oMLX 0.8.4**. Parser file names below are from the public tree `ollama/ollama` at tag `v0.40.13-rc0` (`model/parsers/`), not from a binary of 0.40.18. A parser present in that tree is evidence the family is a first-class Ollama format. It is not evidence a given tag's manifest selects that parser. oMLX family formats are from the current `jundot/omlx` README tool-calling table plus PR #565 (Gemma 4 tools, merged 2026-04-04). The README was read from `main`, not from the 0.8.4 tag.

Catalog check (read-only, `config/backends.yaml` / `config/portal.yaml` on this branch): the three named baselines and the incumbent are seated. `hermes3:8b` and `phi4-mini-reasoning` are also registered. None of the not-on-disk names below appear as a backend id.

## How to read a row

- **Footprint** is the figure printed on the Ollama library page or the Hugging Face file size fetched on 2026-11-28. It is the download, not resident RAM with a KV cache.
- **Context** is the window that page or the vendor card states. Ollama will not serve that window unless `num_ctx` is baked into the tag. This repo already records that `/v1/chat/completions` drops request-time `options.num_ctx` (wiki unit for `lfm2.5:8b-ctx8k`). A stock pull is not a 16K seat.
- **Tool scores** are vendor-reported unless marked. They are not a music-seat measurement. Different vendors use different BFCL versions. Do not rank 52 against 66 as if they were one table.
- Creative lyrics were not measured. "Creative" below means the card's own sampling and whether thinking is on by default, because a thinking trace is what ate context on the incumbent's class of failure.

## Residents (already on disk — the bar, not the sweep)

| Seat id | What it is | Library footprint fetched | Context | Sampling baked or carded | Tool path |
| --- | --- | --- | --- | --- | --- |
| `lfm2.5:8b-ctx16k` | Liquid LFM2.5-8B-A1B, 8.3B total / 1.5B active MoE. Incumbent. Failed continuity. | `lfm2.5:latest` **5.2 GB**, 125K window. Params blob: `temperature 0.2`, `top_k 80`, `repeat_penalty 1.05`. | 128K on the vendor card (`max_position_embeddings` 128000). Library tag says 125K. | Card/docs quickstart uses those same three. Portal music seat **overrides temperature to 0.8** (comment at the music workspace: card 0.2 is for extraction). | Pythonic calls. vLLM parser name `lfm2`. Ollama has `lfm2.go`. Thinking is on in assistant turns (vendor docs). |
| `granite4.1:8b-ctx16k` | IBM Granite 4.1 8B dense. Non-thinking (portal marks `think: false` on the granite 4.1 council seat). | `granite4.1:8b` **5.3 GB**, 128K. | 128K. | Not re-read from a params blob in this sweep. | Ollama library tools family for Granite 4.1. This platform already seats it for tools. |
| `Qwen3.5-9B-oQ4e-mtp` | Qwen3.5-9B, the oMLX oQ4e+MTP artifact, not the Ollama Q4 tag. | Seated file size **not measured here**. Secondary writeups call the Ollama `qwen3.5:9b` tag 6.6 GB. Treat that as a different artifact. | 262,144 native (Qwen). | Ollama `qwen3.5:9b` params blob fetched: `temperature 1`, `top_k 20`, `top_p 0.95`, `presence_penalty 1.5`. Thinking defaults on. | oMLX README lists Qwen3.5 as XML `<function=...>`. Ollama has `qwen35.go`. Vendor BFCL-V4 for the 9B is **66.1** and TAU2-Bench **79.1** (Qwen, via the vdf.ai 2026-10-06 table). |
| `gemma4:e4b-it-qat` | Gemma 4 E4B, effective 4.5B (8B with embeddings). | Library page for `gemma4:e4b-it-qat` **6.1 GB**. Matches the portal comment "~6.1GB". | 128K on the small Gemma 4 sizes. | Params blob: `temperature 1`, `top_k 64`, `top_p 0.95`. | Native function calls. Ollama `gemma4.go`. oMLX Gemma 4 tool parser since PR #565. An independent llama.cpp note (DEV, 2026-11) says Google's sampling with thinking off drops E4B tool accuracy; thinking on restores it. Not re-run here. |

`hermes3:8b` is also on disk (4.7 GB, 128K on the Ollama tags page, Llama 3.1 tool template). It is a tool-specialized tune, not one of the three baselines, and it is not a new pull.

## Excluded before the matrix

| Model | Why it is not in the 15 |
| --- | --- |
| Ministral 3 14B | Ollama `ministral-3:14b` **9.1 GB**. Over 6.5. |
| Gemma 4 12B | Secondary Ollama size **7.7 GB**. Over 6.5. |
| Mistral Nemo 12B | Ollama tags **7.1 GB**. Over 6.5. Native context on that tag is advertised as 1000K, which does not change the weight. |
| Qwen3-30B-A3B, Qwen3.5-27B/35B, Granite 4.2 30B (18 GB), gpt-oss 20B, LFM2.5-24B-A2B (15 GB) | Weight over 6.5 at the quant the library ships. |
| FunctionGemma 270M | Under the 3B–12B class. Google's card says it is a fine-tune base, not a dialogue model. Context in the mobile table is 512–1024. |
| `llama3-groq-tool-use:8b` | Tools are real, weight 4.7 GB, but the Ollama tag is an **8K** window. Stock pull misses 16K. |
| `command-r7b` stock tag | Cohere Command R7B (Dec 2024) has a 128K card and a native tool format (`cohere.go`). The Ollama tag fetched is **5.1 GB and 8K**. Stock pull misses 16K. License is not Apache. |
| OLMo 2 | Ollama tag context is **4K**. `ollama.com/library/olmo3` returned **404** on 2026-11-28, so Olmo 3 was not counted. Ollama's tree does contain `olmo3.go`. |
| EXAONE 3.5 7.8B | `exaone3.5:7.8b` is 4.8 GB and 32K. The tags page fetched does not show a tools chip, and no tool template was verified. Not counted. |
| Gemma 3 / Gemma 3n | Ollama capability tables (third-party re-read of registry templates, 2026-11) mark them vision-only, no tools. A community tool-tune (`orieg/gemma3-tools:4b-ft`, 2.5 GB, 32K) is not a trusted-author build. Not counted. |

## Fifteen not-on-disk candidates

All fifteen have a vendor or Ollama-library statement of tool calling, a direct URL, a quantized footprint ≤ 6.5 GB, and a stated context ≥ 16K on the card or the library tag. Order is not a ranking.

### 1. Granite 4.2 8B

- **Name / size / license / date:** `granite-4.2-8b`. Dense 8B (HF widget says 9B tensors). Apache 2.0. Released **2026-08-25**. Base is Granite-4.1-8B-Base.
- **URLs:** https://huggingface.co/ibm-granite/granite-4.2-8b · https://ollama.com/library/granite4.2:8b · GGUF family https://huggingface.co/ibm-granite/granite-4.2-8b-GGUF
- **Footprint / context:** Ollama `granite4.2:8b` **5.3 GB**, **128K** (library also states a long-context extension to 512K on the card; the 8B sequence length in the design table is 131072).
- **Trusted build:** IBM on Hugging Face and the official Ollama library. No mlx-community repo was fetched.
- **Tools:** OpenAI-schema tools rendered as Qwen3-coder XML: `<tool_call><function=NAME><parameter=KEY>…`. vLLM/SGLang parser `qwen3_coder`. Vendor BFCL v4 **52.39**, τ³-bench **58.06** (HF card).
- **Sampling:** HF card, all tasks: `temperature 1.0`, `top_p 0.95`, no `top_k`. Thinking `max_new_tokens 8192`; non-thinking `2048`. The Ollama page text includes `"temperature": 1`. The same readme also shows an **example** Modelfile of `temperature 0.7`, `top_p 0.9`, `top_k 50`, `num_ctx 8192`, and it says `max_new_tokens` is copied into `num_ctx`. That example disagrees with the card. Do not trust the example. Read `ollama show granite4.2:8b --modelfile` after a pull.
- **Thinking:** On by default (`enable_thinking=true`). Off with `enable_thinking=false`, which closes the think block immediately. `reasoning_effort` low/high. Prior-turn think text is stripped by default (`truncate_history_thinking=true`). That strip is safe for lyrics only if the song spec was in the visible answer, not in the trace.
- **Harness:** Ollama 0.40 tree has `qwen3coder.go` but **no `granite.go`**. Whether this tag selects the coder parser is unproven until `ollama show` and a one-tool call. oMLX's generic `<tool_call>` JSON parser does not match `<function=name>` XML. **oMLX risk is high. Ollama risk is the think default plus a possible baked 8192 context.** Same 5.3 GB as seated Granite 4.1, so the pull tests post-training, not a new memory class.

### 2. Granite 4.2 3B

- Same card, same license, same date, same parsers and sampling. Ollama `granite4.2:3b` **2.2 GB**, 128K. https://ollama.com/library/granite4.2:3b · https://huggingface.co/ibm-granite/granite-4.2-3b
- Vendor BFCL v4 **52.41**, τ³-bench **45.78**. The 3B skips the agentic-coding benches the 8B reports. Same harness risks as the 8B. Weaker lyrics prior than the 8B; only interesting if 5.3 GB is still tight next to ACE-Step.

### 3. Ministral 3 8B Instruct 2512

- **Name / size / license / date:** `Ministral-3-8B-Instruct-2512`. 8.4B language + 0.4B vision (Ollama details: **8.92B** parameters). Apache 2.0. Mistral release **2025-12-02**.
- **URLs:** https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512 · https://ollama.com/library/ministral-3:8b · https://mistral.ai/news/mistral-3
- **Footprint / context:** Ollama tag **6.0 GB**, quantization **Q4_K_M**, tools + vision, **256K**. This is the tightest fit in the sweep (6.0 ≤ 6.5). The vision tower is unused by a text music driver and is part of that 6.0 GB.
- **Trusted build:** Mistral weights and the official Ollama library. Unsloth GGUFs exist; the Ollama tag is the one audited.
- **Tools:** Card: native function calling and JSON. vLLM: `--tool-call-parser mistral` and the Mistral tokenizer (`mistral-common >= 1.8.6`). Ollama 0.40 tree has `ministral.go`. Params blob fetched: **`temperature: 0.15`**. Card: temperature **below 0.1** for production tool use, higher only for creative work, and keep the tool list small.
- **Thinking:** This is the Instruct checkpoint, not `Ministral-3-8B-Reasoning-2512`. No think block by default. That is the property the continuity failure wants.
- **Harness:** Ollama path matches a dedicated parser and a non-thinking instruct model. oMLX README lists Mistral as `[TOOL_CALLS]`; Ministral 3 is arch `mistral3` and ships FP8 instruct weights. **oMLX load is unproven.** Music seat today is an Ollama ctx tag, so the Ollama path is the one that matters. Creative lyrics need a temperature above the baked 0.15, set explicitly, or the model will stay in tool-extraction mode.

### 4. Ministral 3 3B Instruct 2512

- Same family and date. Ollama `ministral-3:3b` **3.0 GB**, 256K, tools + vision. https://ollama.com/library/ministral-3:3b · https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512
- Card's own base MMLU rises from 0.707 (3B) to 0.761 (8B). Same parser and the same baked `temperature 0.15` pattern as the 8B page (params blob fetched on the 3B URL). Use only as the memory spare of #3, not as a second A/B slot.

### 5. Qwen3.5-4B

- **Name / size / license / date:** `Qwen3.5-4B`. About 4.2B–4.7B dense depending on which card counts vision. Apache 2.0. Qwen small-series announcement **2026-03-02**. Hybrid Gated DeltaNet + attention. Text, image, video.
- **URLs:** https://huggingface.co/Qwen/Qwen3.5-4B · https://ollama.com/library/qwen3.5:4b · MLX https://huggingface.co/mlx-community/Qwen3.5-4B-4bit (~3.0 GB, third-party index of that repo)
- **Footprint / context:** Ollama library page lists a llamacpp artifact whose model blob is **2.6 GB Q4_K_M** (4.21B) plus a **676 MB BF16** projector, and a separate MLX pack at **4.0 GB**. Context **262,144**. Tools, vision, thinking chips on the library page.
- **Sampling baked on the GGUF variant** (params blob fetched): `temperature 1`, `top_k 20`, `top_p 0.95`, `presence_penalty 1.5`. GGUF cards that quote the Qwen3.5 card add a non-thinking general preset: `temperature 0.7`, `top_p 0.8`, `top_k 20`, `presence_penalty 1.5`. Qwen also tells operators to keep a long context if thinking stays on.
- **Tools:** Same Qwen3.5 XML as the seated 9B. Ollama `qwen35.go`. oMLX already understands this family (the 9B seat is the proof that the architecture loads; the 4B checkpoint itself is unproven). Vendor BFCL-V4 **50.3** and TAU2 **79.9** for the 4B vs **66.1 / 79.1** for the 9B (same secondary table). The 4B does not beat the resident 9B on the number Qwen published. It only saves weight.
- **Harness:** Thinking on by default. For a music driver, pass `enable_thinking=false` / Ollama `think: false`, and use the non-thinking sampling preset. Do not pull this instead of the seated 9B.

### 6. Qwen3-4B-Instruct-2507

- **Name / size / license / date:** Non-thinking instruct checkpoint, distinct from the hybrid `qwen3:4b`. Apache 2.0. The 2507 refresh is the August 2025 Qwen3 instruct line (Ollama tag name `qwen3:4b-instruct`).
- **URLs:** https://ollama.com/library/qwen3:4b-instruct · https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507
- **Footprint / context:** Ollama tags page **2.5 GB**, **256K**. Page blob id on the tag URL: `0edcdef34593`, 2.5 GB. FP16 sibling is listed at 8.1 GB, which confirms the 2.5 GB tag is the quantized instruct, not the hybrid 40K model.
- **Tools:** Qwen3 family, Ollama tools chip, `qwen3.go`. Format is JSON inside `<tool_call>`, which oMLX's generic Qwen parser is built for. Official non-thinking sampling, as copied on Qwen3 cards: `temperature 0.7`, `top_p 0.8`, `top_k 20`. Confirm on `ollama show` before seating; this sweep did not see a params blob on that tag page.
- **Harness:** Best small Qwen *setup* for a driver that must not spend the window on a think trace. Creative quality at 4B is the open question, and it is a 2025 checkpoint, not a 2026 one. oMLX architecture support for Qwen3 is the common case; still unproven for this exact repo id.

### 7. Qwen3-8B

- Ollama `qwen3:8b` page: **5.2 GB**. The tags index binds **5.2 GB and 40K** to `qwen3:latest`. That is the default 8B, not the 256K 4B/30B tags. https://ollama.com/library/qwen3:8b · https://huggingface.co/Qwen/Qwen3-8B
- Hybrid thinking model. Tools via `qwen3.go`. Card sampling for thinking mode is `temperature 0.6`, `top_p 0.95`, `top_k 20` (Qwen3 cards; not re-fetched from the 8B README in this run). 40K meets 16K and does not meet 32K. A music session with tool transcripts can fill 40K; do not assume headroom. Same "think eats the spec" risk as the incumbent unless thinking is forced off.

### 8. Qwen3-4B (hybrid)

- Ollama `qwen3:4b` **2.5 GB**, **256K** (tags page). https://ollama.com/library/qwen3:4b
- This is the hybrid think/no-think 4B, not row 6. Same parser. Prefer row 6 when the job is tool turns plus lyrics, because 2507-Instruct was trained not to open a think block. Counting both because they are different checkpoints and both fit.

### 9. Phi-4-mini-instruct

- **Name / size / license / date:** `Phi-4-mini-instruct`, **3.8B**, MIT. Microsoft release with function calling in the Phi-4 mini line (Ollama requires 0.5.13+; library page still says updated 1 year ago as of this fetch).
- **URLs:** https://huggingface.co/microsoft/Phi-4-mini-instruct · https://ollama.com/library/phi4-mini · Unsloth GGUF https://huggingface.co/unsloth/Phi-4-mini-instruct-GGUF
- **Footprint / context:** Ollama `phi4-mini:latest` **2.5 GB**, **128K**. Unsloth/Atomic listings of the same Q4_K_M file: **2.49 GB**. The FP16 Ollama sibling on the tags page is advertised at **4K**, so do not pull `phi4-mini:3.8b-fp16` for this seat.
- **Tools:** Card format is `<|tool|>` JSON in the system prompt, not a ChatML tool_call. Ollama marks the tag `tools`, so its template is what turns an OpenAI `tools` array into that format. There is no `phi.go` in the 0.40.13 parser directory listing fetched; support is template-driven. oMLX's published parser table has no Phi row.
- **Sampling:** Microsoft's generation examples use `temperature 0.0` (cited by the Atomic Chat card from the Microsoft card). The Ollama page fetched has **no params blob**. Lyrics at temperature 0 will be stiff. Raising it is a departure from the card and has to be part of the A/B, not a silent override.
- **Harness:** `phi4-mini-reasoning` is already seated and is a **different** model. Do not point the music seat at the reasoning tag. Context on the instruct Q4 tag is the 128K one.

### 10. SmolLM3-3B

- **Name / size / license / date:** `HuggingFaceTB/SmolLM3-3B`. **3.08B**. Apache 2.0. **2025-07-08**.
- **URLs:** https://huggingface.co/HuggingFaceTB/SmolLM3-3B · Unsloth GGUF https://huggingface.co/unsloth/SmolLM3-3B-GGUF
- **Footprint / context:** Unsloth `SmolLM3-3B-Q4_K_M.gguf` is **1,915,306,528 bytes (1.92 GB)** (HF tree API). GGUF metadata context **65,536**. Card: 64K trained, 128K with YaRN. No Ollama library tag (`/library/smollm3` returned 404).
- **Sampling:** Card: `temperature 0.6`, `top_p 0.95`. Thinking **on by default** (`enable_thinking` defaults true, `/think`).
- **Tools:** XML JSON-in-`<tool_call>` or Python `<code>` calls. vLLM uses `--tool-call-parser hermes`. Two template bugs are documented by the authors on the HF discussions: tool-role messages are rendered as **`user`** (#16, left that way on purpose), and structured `tool_calls` on assistant messages are **not rendered** back into the prompt (#44, 2025-11-25). A pipeline that sends OpenAI-style tool results will show the model its own calls incorrectly.
- **Harness:** **Do not pull for this seat.** The template will desync multi-turn tool state. That is the same class of failure as dropping turn 1, produced by the harness rather than by weights. oMLX will not fix a template that never emits the call.

### 11. Gemma 4 E2B

- **Name / size / license / date:** `gemma-4-E2B-it`. Effective **2.3B** (5.1B with embeddings). Apache 2.0. Gemma 4 public line is 2026 (QAT weights posted by Google on 2026-06-05).
- **URLs:** https://ollama.com/library/gemma4:e2b · QAT tag fetched https://ollama.com/library/gemma4:e2b-it-qat · https://huggingface.co/google/gemma-4-E2B-it (vendor id as cited by the Ollama model-card text)
- **Footprint / context:** `gemma4:e2b-it-qat` page **4.3 GB** with a 3.3 GB component. Tags page `gemma4:e2b-it-q4_K_M` **4.6 GB**, 128K. Tools, vision, thinking, audio.
- **Sampling:** Same Gemma 4 card block the E4B page prints: `temperature 1.0`, `top_k 64`, `top_p 0.95`.
- **Tools:** Native, Ollama `gemma4.go`, oMLX Gemma 4 parser. This is the same stack as the seated E4B.
- **Harness:** Pulling E2B does not buy a new parser or a new sampling contract. It buys about 1.5–1.8 GB back from the 6.1 GB E4B and a smaller model. Vendor Tau2 averages cited second-hand (vdf.ai): E2B 24.5, E4B 42.2. Not a reason to leave the resident E4B.

### 12. Nemotron 3 Nano 4B

- **Name / size / license / date:** `NVIDIA-Nemotron-3-Nano-4B`. **3.97B**. Hybrid Mamba-2 + MLP with four attention layers, compressed from Nemotron Nano 9B v2. **NVIDIA Nemotron Open Model License** (not Apache). HF release date on the card: **2026-03-16**. Model dates Dec 2025–Jan 2026.
- **URLs:** https://huggingface.co/nvidia/NVIDIA-Nemotron-3-Nano-4B-BF16 · https://ollama.com/library/nemotron-3-nano:4b · Q4 tag https://ollama.com/library/nemotron-3-nano:4b-q4_K_M
- **Footprint / context:** Ollama tags: the 4B band is **2.8–2.9 GB** at **256K**. `nemotron-3-nano:4b-q4_K_M` is the 2.9 GB class tag. `4b-bf16` is **8.0 GB** (over budget). The 30B-A3B tags are 18 GB and up. Card context **262,144**.
- **Tools:** vLLM `--tool-call-parser qwen3_coder` plus a **custom** `nano_v3` reasoning parser downloaded from the HF repo. Vendor BFCL v3 **61.1** in both reasoning-off and reasoning-on (not BFCL v4). Ollama 0.40 tree has `nemotron3nano.go`, so the library tag is aimed at that parser.
- **Sampling:** Card: reasoning `temperature 1.0`, `top_p 0.95`. **Tool calling `temperature 0.6`, `top_p 0.95`.** `enable_thinking` defaults **true**; pass false to skip the trace, with the card's warning that hard prompts get worse.
- **Harness:** Mamba-hybrid is not in the oMLX README architecture list. **Do not plan this on oMLX.** Ollama is the only path this audit can point at, and only the Q4 tag. English-first card. Lyrics are not an advertised use. License must be accepted before a pull. Worth a third A/B slot only as a small new architecture, not as a model that has beaten the resident 9B on a shared board.

### 13. Llama 3.1 8B Instruct

- Ollama `llama3.1:8b` / `llama3.1:latest` **4.9 GB**, **128K**, tools. https://ollama.com/library/llama3.1:8b · https://huggingface.co/meta-llama/Llama-3.1-8B-Instruct
- License: Llama 3.1 community license. Parser is the standard Llama 3.1 tool template (template-driven; the 0.40 tree listing has no `llama.go`). Mature tool path, 2024 weights. Creative chat is acceptable and not competitive with 2026 8B–9B cards on vendor agent benches. A known-good control if the A/B needs a non-thinking baseline that is not Granite. Not a favorite over rows 1 and 3.

### 14. Llama 3.2 3B Instruct

- Ollama `llama3.2:latest` **2.0 GB**, **128K**, tools chip. https://ollama.com/library/llama3.2:3b · https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct
- Independent Ollama schema tests (2026-11, LangChain4j, n=60) put `llama3.2:3b` at 30/60 valid tool answers, with schema misses. That is below the music seat's eight-tool list. Counted because the library claims tools and the weight fits. **Not a pull.**

### 15. Qwen2.5-7B-Instruct

- Ollama `qwen2.5:7b-instruct` **4.7 GB**, **32K**. https://ollama.com/library/qwen2.5:7b · https://huggingface.co/Qwen/Qwen2.5-7B-Instruct
- Apache 2.0. The generation of tool-calling that Ollama's own docs still use as the reference template. 32K meets the floor and leaves little room once eight tool schemas and two music turns are in the prompt. Superseded for this job by Qwen3 and Qwen3.5, which is why it is last. No `top_k` was fetched from the tag page in this run.

## Setup risk matrix

| # | Tag to pull | ≤6.5 GB | Context on the artifact | Ollama 0.40 parser evidence | oMLX 0.8.4 | Think default | Sampling conflict for lyrics + tools |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `granite4.2:8b` | 5.3 | 128K advertised; confirm baked `num_ctx` | `qwen3coder.go` exists; tag selection unproven | High risk (XML shape) | On | Card 1.0/0.95. Ignore the readme's 0.7 example until `ollama show` |
| 2 | `granite4.2:3b` | 2.2 | 128K advertised | Same as #1 | Same | On | Same |
| 3 | `ministral-3:8b` | 6.0 Q4_K_M | 256K advertised | `ministral.go` | Unproven (`mistral3`) | Off (Instruct) | Baked 0.15. Raise only for the lyric turn |
| 4 | `ministral-3:3b` | 3.0 | 256K | `ministral.go` | Unproven | Off | Same 0.15 |
| 5 | `qwen3.5:4b` | 2.6 + 0.68 projector, or 4.0 MLX | 262K | `qwen35.go` | Same family as the seated 9B | On | Baked 1.0/0.95/top_k 20. Non-thinking preset is 0.7/0.8 |
| 6 | `qwen3:4b-instruct` | 2.5 | 256K | `qwen3.go` | Qwen JSON tool_call likely | Off | Card non-thinking 0.7/0.8/20; confirm blob |
| 7 | `qwen3:8b` | 5.2 | 40K on `latest` | `qwen3.go` | Likely | On | Thinking preset 0.6/0.95/20 |
| 8 | `qwen3:4b` | 2.5 | 256K | `qwen3.go` | Likely | On | Same family as #7 |
| 9 | `phi4-mini` | 2.5 | 128K on the Q4 tag | Template, no phi parser file | No Phi row | Off | Card examples at temperature 0 |
| 10 | SmolLM3 Q4_K_M | 1.92 | 64K GGUF / 128K YaRN | No library tag; hermes parser in vLLM | Template bug, not an engine bug | On | 0.6/0.95. **Template breaks tool history** |
| 11 | `gemma4:e2b-it-qat` | 4.3 (Q4_K_M tag 4.6) | 128K | `gemma4.go` | Gemma 4 parser present | Controllable | 1.0/0.95/top_k 64. Same contract as seated E4B |
| 12 | `nemotron-3-nano:4b-q4_K_M` | 2.9 | 256K | `nemotron3nano.go` | Not listed (Mamba hybrid) | On | Tools: 0.6/0.95. Needs custom reasoning parser on vLLM; Ollama tag may hide that |
| 13 | `llama3.1:8b` | 4.9 | 128K | Llama 3.1 template | Generic tool_call if the template emits it | Off | Not fetched |
| 14 | `llama3.2:3b` | 2.0 | 128K | Llama 3.2 template | Same caveat | Off | Independent test: weak schema compliance |
| 15 | `qwen2.5:7b-instruct` | 4.7 | 32K | Qwen template | Qwen JSON tool_call | Off | 32K is the practical ceiling |

Shared harness rule for every row: bake `PARAMETER num_ctx 16384` (or 32768) into a derived tag. Do not pass `num_ctx` only on the request. Force thinking off on rows 1, 2, 5, 7, 8, 10, and 12 before judging continuity. Leave it on only if a probe shows tool JSON collapsing without the trace, and then budget the trace so it cannot evict the song spec.

## Recommendation

Nothing in this sweep **clearly beats** the resident `Qwen3.5-9B-oQ4e-mtp` on setup safety and published tool numbers at once. That seat is already the Qwen3.5 parser this platform runs, already inside the 6.1 GB band the brief states, and its published BFCL-V4 (66.1) is the highest vendor figure among the small models whose cards were opened. `gemma4:e4b-it-qat` is the other resident with a native parser on both Ollama and oMLX. `granite4.1:8b-ctx16k` is the non-thinking tool seat the platform already trusts. Replacing any of them with a smaller sibling of the same family (Qwen3.5-4B, Gemma 4 E2B, Granite 4.2 3B) does not answer the continuity failure.

Two not-on-disk models are worth a pull **into the A/B the orchestrator already owns**, because they change the harness rather than repeating it:

1. **`granite4.2:8b`** — same 5.3 GB and 128K as Granite 4.1, Apache, official library, post-trained for tool use with a think switch. It is the 4.1 successor. It does not outscore the Qwen3.5-9B on a shared board. Pull it to see whether 4.2's tool post-training fixes what 4.1 would still miss, with thinking forced off and `num_ctx` baked. If `ollama show` reveals `num_ctx 8192` or no tools capability, do not seat it.
2. **`ministral-3:8b`** — 6.0 GB Q4_K_M, 256K advertised, dedicated `ministral` parser, Instruct so there is no think trace, temperature 0.15 already in the tool-stable range. The 6.0 GB is the whole budget; vision weights are dead weight. oMLX is the wrong engine for the first probe. Raise temperature only on the lyric turn, not on `music_start`.

Optional third, not a claim of a win: **`nemotron-3-nano:4b-q4_K_M`** (2.9 GB, 256K, vendor BFCL v3 61.1, think switch, Ollama parser file present). Only if the operator wants one new architecture under 3 GB. Stay on Ollama. Read the NVIDIA license first. Skip it if the tag does not report `tools` in `ollama show`.

Do not pull: SmolLM3 (template), Llama 3.2 3B (schema tests), Phi-4-mini as a lyrics model (temperature 0 and a private tool wrapper), Qwen3.5-4B or Gemma 4 E2B (smaller copies of residents), Command R7B or Groq-tool-use stock tags (8K), anything over 6.5 GB.

## Commands the orchestrator runs

No portal config edits in this lane. Probes are stock Ollama on the host that already runs 0.40.18. They do not load ACE-Step.

```bash
ollama show granite4.2:8b --modelfile
ollama show ministral-3:8b --modelfile
ollama show nemotron-3-nano:4b-q4_K_M --modelfile
```

Before those tags exist, `ollama pull` is the operator's decision. After a pull, the modelfile must show a tools-capable `TEMPLATE`, `PARAMETER temperature` matching the card row above, and `PARAMETER num_ctx` ≥ 16384. If `num_ctx` is missing or ≤ 8192, build a derived tag (same pattern as `lfm2.5:8b-ctx16k`) before any music turn. A request-time `options.num_ctx` will not stick through `/v1/chat/completions`.

One-tool smoke, thinking off, after the pull. A pass is `"tool_calls"` with `name` `music_start` and the three arguments. A fail is prose that describes the call, a `<tool_call>` string left in `content`, or an empty `tool_calls`.

```bash
curl -sS http://127.0.0.1:11434/api/chat -d '{
  "model": "granite4.2:8b",
  "think": false,
  "stream": false,
  "messages": [{"role": "user", "content": "Start an original song. Female vocal, 96 BPM, key of A minor, indie folk, title Night Market."}],
  "tools": [{"type": "function", "function": {
    "name": "music_start",
    "description": "Start music generation",
    "parameters": {"type": "object", "properties": {
      "title": {"type": "string"},
      "bpm": {"type": "integer"},
      "tags": {"type": "string"}
    }, "required": ["title", "bpm", "tags"]}
  }}]
}'
```

Repeat with `ministral-3:8b`. Then a second turn that only says "use the same key and BPM, change the title to Night Market (reprise)" and must reuse A minor and 96. Reuse of the numbers is the continuity check `8c6f0ff59` failed. Do not score the lyric text by hand in place of that check.

## Sources fetched 2026-11-28

- HF cards: `ibm-granite/granite-4.2-8b`, `mistralai/Ministral-3-8B-Instruct-2512`, `nvidia/NVIDIA-Nemotron-3-Nano-4B-BF16`, `HuggingFaceTB/SmolLM3-3B` (via the Unsloth GGUF metadata and the published discussions #16 and #44).
- HF tree API: `unsloth/SmolLM3-3B-GGUF` file size for `SmolLM3-3B-Q4_K_M.gguf`.
- Ollama library pages and tag indexes: `granite4.2`, `granite4.1`, `ministral-3`, `qwen3`, `qwen3.5`, `qwen2.5`, `phi4-mini`, `gemma4`, `lfm2.5`, `llama3.1`, `llama3.2`, `hermes3`, `nemotron-3-nano`, `command-r7b`, `mistral-nemo`, `llama3-groq-tool-use`, `olmo2`. `smollm3` and `olmo3` returned 404.
- Ollama parser directory listing at `v0.40.13-rc0`.
- oMLX README tool table and release 0.8.4 notes; PR #565 for Gemma 4 tools.
- Liquid docs quickstart for LFM2.5-8B-A1B sampling (`temperature 0.2`, `top_k 80`, `repetition_penalty 1.05`).
- Secondary only, and labeled as such wherever a number came from them: vdf.ai small-model table (2026-10-06) for the Qwen3.5 and Gemma 4 Tau/BFCL splits; localaimaster / ma-no for the Ollama `qwen3.5:9b` 6.6 GB figure; Atomic Chat for Phi-4 temperature 0.0; the 2026-11 LangChain4j note for Llama 3.2 3B schema misses.

## What this file does not claim

No weight was loaded. No tool call was executed. No lyric was graded. "Fits in 6.5 GB" means the published file size, not file plus KV cache plus ACE-Step at the same time. The orchestrator measures that on the quiet host.
