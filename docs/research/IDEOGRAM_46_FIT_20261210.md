> **Operator decision (2026-12-10):** the "ignore" verdicts below are overridden. Needing a new runtime or swap is a trial cost, not a reason to ignore. Ideogram 4.0 (`mflux-generate-ideogram4` already installed) and 4.6 Dev are **trials**; see `LANDSCAPE_SECOND_PASS_20261210_v2-agy-neon.md` (ranked #1).

# Ideogram 4.6 Dev and Ideogram 4.0 — fit for Portal's image path

Research only. Written 2026-12-10 from published pages and this worktree. Nothing was downloaded, and nothing was generated on this Mac. The 2026-12-10 landscape note named in the brief is not in this worktree and not under `docs/research/` in the live portal-5 checkout. The image design of record here is the MFLUX roster. The closest dated survey, `docs/research/LANDSCAPE_20261205.md`, has no image-model section.

## Verdict

| Release | Verdict | Blocking condition |
| --- | --- | --- |
| Ideogram 4.6 Dev (open weights, 2026-12-09) | **ignore** | Portal's image engine is the `mflux-generate-*` family CLIs. The current MFLUX model table lists Ideogram 4 (June 2026) and does not list 4.6. The official runner is PyTorch. A community MLX pack exists for a different app and is not a Portal binary. |
| Ideogram 4.0 (open weights, 2026-06-03) | **ignore** | An MLX text-to-image loader exists and still does not earn a roster seat: it does not edit, the independent open-weights text-to-image board does not put it ahead of FLUX 3 Image Klein, and the typography/edit seat is already `qwen-2.1`. |

**Keep** the current roster. Do not add a family, and do not replace `flux3-klein`.

The brief's "what Portal routes now" is four keys, not Klein alone. Default text-to-image is `flux2-klein`. `flux3-klein` is the quality and multi-reference seat. `qwen-2.1` is legible text and instruction edits. `z-image` is the permissive photoreal fallback (`config/portal.yaml` lines 3525–3528; `portal/modules/media/tools/mflux_mcp.py` lines 9–13 and 90 and 105–118).

## Where the image path actually is

`config/portal.yaml` turns the `image` module on (lines 44–45) and declares host-native `portal-mflux` on port 8933, off until installed (lines 422–430). The image workspace is a variant of `auto-audio` (lines 3497–3531). Its driver is `Qwen3.5-9B-oQ4e-mtp`, noted there as about 5.5 GB, and its tools are `generate_image`, `edit_image`, `image_start`, `image_status`.

`mflux_mcp.py` shells out to one binary per family (`MFLUX_MODEL_BIN`, lines 83–88). Edits use a separate `*-edit` binary and repeatable `--image-paths` (lines 112–118 and 186–224). `edit_image` takes one `image_url` and a prompt. The signature has no mask (lines 301–333). Jobs are one subprocess each and exit when the file is written (lines 17–20). Admission runs first (`admit`, line 285 and line 316).

`_admission.py` holds raw peak working-set estimates. `mflux:flux3-klein` is 23.0 GB, annotated as an upstream q8 peak of 22.8 GB at 1024² on an M4 Pro, not measured in this lane (line 45). `admit()` adds `MEMORY_HEADROOM_GB` (default 4.0, line 67) and, when free memory is short, asks the Pipeline to unload idle residents (lines 207–253). An unknown key is estimated at 16 GB (lines 183–186). The host budget these numbers sit under is the M4 Pro 64 GB unified-memory ceiling in `KNOWN_LIMITATIONS.md` (the 2026-10-21 host line at line 152, and the refusal section at line 827). CLAUDE.md rules 8 and 14 keep image generation on the host MLX layer and on arm64. PyTorch in the Pipeline image is out of scope, and a PyTorch MPS app is a different engine from this module.

## 1. Architecture, precision, disk

Both releases are flow-matching single-stream Diffusion Transformers. The DiT spec matches: 9.3B, width 4608, 34 layers, 18 heads, SwiGLU intermediate 12288, AdaLN width 512, 3D MRoPE, 128 latent channels. The text encoder is frozen Qwen3-VL-8B-Instruct, with hidden states taken from 13 intermediate layers and concatenated.

Sources: [Ideogram 4.6 README](https://github.com/ideogram-oss/ideogram4.6/blob/main/README.md), [4.6 architecture note](https://github.com/ideogram-oss/ideogram4.6/blob/main/docs/model_architecture.md), [Ideogram 4 README](https://github.com/ideogram-oss/ideogram4/blob/main/README.md), [4.0 technical post](https://ideogram.ai/blog/ideogram-4.0/).

They differ in three places that decide memory and editing:

- **4.6 Dev has no classifier-free guidance.** One transformer pass per step, 12 steps, preset `V4_6_TURBO_12`. Reference-image latents are packed into the same sequence (4×4 latent patches, 512 channels per token, up to 20480 reference tokens). Output cap is 4096×4096 total pixels, sides 256–8192, multiples of 16, aspect at most 6:1. Each side of a reference is a multiple of 32 after an 8× VAE downsample ([inference doc](https://github.com/ideogram-oss/ideogram4.6/blob/main/docs/inference.md)).
- **4.0 has dual-branch classifier-free guidance** and a native resolution cap of 2048 on a side, multiples of 16, aspect at most 6:1. Ideogram's own post names the four parts: frozen Qwen3-VL-8B, the 34-layer DiT, a flow-matching Euler sampler with asymmetric CFG, and a frozen FLUX.2 VAE ([post on X, 2026-06-05](https://x.com/ideogram_ai/status/2062956406341517608)). MFLUX says the same VAE is the FLUX.2 Klein VAE ([Ideogram 4 README in mflux](https://github.com/mflux-community/mflux/blob/main/src/mflux/models/ideogram4/README.md)).
- **4.6's architecture note says "VAE" and does not name the checkpoint family.** The 8× downsample and 32-channel latent match the 4.0 FLUX.2 VAE, and that identification for 4.6 is an inference from those numbers, not a sentence in the 4.6 architecture note.

The 9.3B figure is the DiT. The text encoder is a separate 8B VLM. A third-party split of the 4.0 FP8 checkpoint counts a second 9.29B unconditional transformer plus a 6.60B text tower, 25.19B weights in the pack when both branches are stored ([jlweights/Ideogram-4-IQ4_M](https://huggingface.co/jlweights/Ideogram-4-IQ4_M)). That second tower is what CFG costs. 4.6's no-CFG sampler does not have it.

**4.6 published weights** ([model zoo](https://github.com/ideogram-oss/ideogram4.6/blob/main/README.md)):

| Repo | Quant | Download | Hardware | Diffusers |
| --- | --- | --- | --- | --- |
| `ideogram-ai/Ideogram-4.6-dev` | bf16 | 38 GB | All | Yes |
| `ideogram-ai/Ideogram-4.6-dev-fp8` | fp8 | 21 GB | All | No |
| `ideogram-ai/Ideogram-4.6-dev-nf4` | nf4 | 14 GB | CUDA, ROCm | No |

Those sizes include the text encoder, the VAE, and the 2.9 GB magic-prompt LoRA. Vendor claim, same page: fp8 or nf4 "fits on a single 24 GB GPU". No generation-peak figure is published for Apple unified memory. bf16 is the only pack Diffusers loads.

**4.0 published weights** ([model zoo](https://github.com/ideogram-oss/ideogram4/blob/main/README.md)): `ideogram-ai/ideogram-4-nf4` (CUDA, Diffusers yes) and `ideogram-ai/ideogram-4-fp8` (all hardware, Diffusers no). No bf16 pack and no download size in that table. MFLUX measures the FP8 checkpoint at 26 GB on disk, and the same README's warning says about 28 GB ([quantization table and gate note](https://github.com/mflux-community/mflux/blob/main/src/mflux/models/ideogram4/README.md)).

## 2. MLX on Apple silicon

**4.6 Dev: no MFLUX loader.** The MFLUX README model table, fetched with this note, lists Ideogram 4 at June 2026, 9B, text-to-image, training "No", credited to PR #433. It does not list 4.6 ([mflux README](https://github.com/mflux-community/mflux)). A search of that repository's issues and pull requests for a 4.6 port returned no open port. Official quick start is PyTorch, including the Apple Silicon wheel from pytorch.org, then `pip install .` of `ideogram-oss/ideogram4.6`. Diffusers support is the bf16 repo only. nf4 is CUDA and ROCm.

A day-one community MLX pack does exist, and it is not this module's shape. [Ouinche/Ideogram-4.6-dev-MLX-4bit](https://huggingface.co/Ouinche/Ideogram-4.6-dev-MLX-4bit) is an independent BF16→Q4 affine (group 64) conversion for the DiffusionBear app: `image-model/` 9.0 GiB, optional magic-prompt pack 5.4 GiB. The card says it is not parity-validated. Their own table, on a 16 GB M4 Pro VM at 512×768, 10 steps, no magic prompt: median 54.08 s, max MLX peak 5.96 GB, with staged loading (text encoder, then DiT, then VAE). That peak is the publisher's measurement on a VM at a small size. It is not an `mflux-generate-*` binary, so `mflux_mcp.py` cannot call it.

Draw Things' 2026-07-16 update added the Ideogram 4 series (8-bit / 6-bit), not 4.6, and it is their app, not MFLUX ([Draw Things, 2026-07-20](https://x.com/drawthingsapp/status/2079346962697167060)). This repo already rejected Draw Things and DiffusionKit as the image engine because they are GUI-centric or Swift-first (`docs/media/MEDIA_OVERHAUL_RESEARCH.md` line 56). No DiffusionKit model list naming Ideogram 4 or 4.6 turned up in this pass. No `mlx-community` Ideogram repo turned up either. The MLX weights that did are under `mflux-community`, `MLXBits`, `SceneWorks`, `jlweights` (4.0) and `Ouinche` (4.6).

**4.0: MFLUX text-to-image is real.** `mflux-generate-ideogram4` loads `ideogram-ai/ideogram-4-fp8`, checks JSON captions, and exposes presets `V4_DEFAULT_20`, `V4_QUALITY_48`, and `V4_TURBO_12`. Shared `--steps` and `--guidance` are ignored. The same README's unsupported list is image-to-image, training, the hosted Magic Prompt API, and non-FP8 layouts. `mflux-save -q 8` and `-q 4` write MLX affine checkpoints. Community packs of that conversion are [mflux-community/ideogram-4-mflux-bf16](https://huggingface.co/mflux-community/ideogram-4-mflux-bf16) (27.0 GB), [q8](https://huggingface.co/mflux-community/ideogram-4-mflux-q8) (27.9 GB), [q6](https://huggingface.co/mflux-community/ideogram-4-mflux-q6) (21.4 GB), [q5](https://huggingface.co/mflux-community/ideogram-4-mflux-q5) (18.1 GB), [q4](https://huggingface.co/mflux-community/ideogram-4-mflux-q4) (14.9 GB), converted 2026-08-11, license tag `ideogram-4-non-commercial` ([q8 card](https://huggingface.co/mflux-community/ideogram-4-mflux-q8)).

That loader is still the wrong integration for this module until a measured peak exists and a seat decision needs it. The installed `~/.portal5/mflux` version was not inspected.

## 3. Other quants

Official 4.6 quants are the fp8 and nf4 repos above. A ComfyUI write-up lists separate int8 files (`ideogram_4.6_int8_convrot.safetensors` 9.6 GB, `qwen3vl_8b_int8_convrot.safetensors` 9.4 GB, magic-prompt LoRA 0.8 GB) ([ComfyUI Wiki, 2026-12-09](https://comfyui-wiki.com/en/news/2026-12-09-ideogram-4-6-dev)). Those are a third-party repack. The 0.8 GB LoRA file is not the 2.9 GB figure in Ideogram's own download size. No official GGUF for 4.6 showed up in the model zoo.

Official 4.0 quants are fp8 and nf4. MFLUX's own `mflux-save` table: FP8 source 26 GB, q8 26 GB, q4 14 GB on disk. Conversion peak RSS on an M5 Pro / 64 GB, which is the quantize pass and not a generation: q8 28.7 GB, q4 22.0 GB ([same mflux README](https://github.com/mflux-community/mflux/blob/main/src/mflux/models/ideogram4/README.md)). SceneWorks, a different Rust/MLX engine, publishes packed Q4 ~14 GB disk / ~28 GB peak at 1024² and packed Q8 ~27 GB disk / ~40 GB peak at 1024², measured on a 128 GB Mac ([SceneWorks/ideogram-4-mlx](https://huggingface.co/SceneWorks/ideogram-4-mlx)). Transformer Lab published a CUDA INT8 and a GGUF Q4_K / Q8_0 of 4.0 for a 3090 ([their 2026-06-09 note](https://transformerlab.ai/blog/quantizing-ideogram-4/)). GGUF is not the arm64 MLX path this module uses. `MLXBits/ideogram-4-mlx-q4` tells readers to use the `mflux-community` packs instead, because current mflux does not load the mlx-forge layout ([card notice](https://huggingface.co/MLXBits/ideogram-4-mlx-q4)).

## 4. Licence and the Hugging Face gate

Weights and code are split on both releases. Code is Apache-2.0. Weights are gated: the README says an unaccepted gate fails the download with `404` / `GatedRepoError`, and a token (`hf auth login` or `HF_TOKEN`) is required. MFLUX adds that an approved account still gets `401`/`403` if the process has no token.

**4.6 weights** ([licence, last updated 2026-12-09](https://github.com/ideogram-oss/ideogram4.6/blob/main/model_licenses/LICENSE-IDEOGRAM-4-6-NON-COMMERCIAL)): non-commercial use, including personal research, experimentation, and hobby projects (section 1(d)(iii)). Commercial use is allowed only while annual revenue of the user and affiliates is under US$1,000,000, and the same test applies to an employer or client the model is run for (section 2(b)). A Model Service — API, SDK, endpoint, hosted inference, marketplace, white-label — is not covered (section 2(c)). Letting end users drive the model through the product's own UI is carved out of "Model Service" only when those users receive neither a copy of the weights nor programmatic access. Portal's MCP tools are programmatic. A personal local non-commercial stack fits section 1(d). Offering `generate_image` as an API does not, without a separate agreement. Outputs may not be used to train a competing model (section 7). Use restrictions include surveillance, biometrics, and the Acceptable Use Policy at ideogram.ai.

**4.0 weights** ([licence, last updated 2026-06-03](https://github.com/ideogram-oss/ideogram4/blob/main/model_licenses/LICENSE-IDEOGRAM-4-NON-COMMERCIAL)): non-commercial only. Section 2 has no revenue carve-out. Personal hobby and research use is the same 1(d)(iii) clause. The [4.0 press release](https://ideogram.ai/news/ideogram-4.0/) calls the release "a commercial license". The licence file does not. The file is the grant.

## 5. Quality against the current roster

Independent boards, fetched 2026-12-10. Vendor charts are labelled as vendor charts. No image was generated here.

**Text-to-image, Artificial Analysis AA-Image-T2I v2.1, open weights, overall** ([board](https://artificialanalysis.ai/image/leaderboard/text-to-image/open-weights)). Elo, 95% interval, higher is better. FLUX.2 [dev] is the anchor at 1000. The price column is API price, so these rows are the hosted open-weight models, not a local q8 run on this Mac.

| Model | Elo | Interval | Samples |
| --- | --- | --- | --- |
| Qwen-Image-2.1 | 1046 ±11 | 1035–1057 | 6,913 |
| FLUX 3 Image Klein | 1038 ±11 | 1027–1049 | 6,372 |
| Ideogram 4.0 (Quality) | 1023 ±10 | 1013–1033 | 11,873 |
| Ideogram 4.0 | 1001 ±10 | 991–1011 | 11,258 |
| Z-Image Turbo | 935 ±11 | 924–946 | 9,384 |
| FLUX.2 [klein] 9B | 930 ±10 | 920–940 | 12,007 |
| FLUX.2 [klein] 4B | 836 ±12 | 824–848 | 7,659 |

Klein's interval and Ideogram 4.0 (Quality)'s interval overlap, so Quality is not a clear loss to Klein. Ideogram 4.0 (the $60/1k row, not Quality) sits entirely below Klein. Both Ideogram rows sit below Qwen-Image-2.1, whose interval does not overlap Ideogram 4.0 (Quality). Portal's typography seat is `qwen-2.1`, the turbo tag (`mflux_mcp.py` line 108), which is not this Qwen-Image-2.1 row. Z-Image Turbo and both FLUX.2 Klein sizes sit well below Ideogram 4.0. Ideogram 4.6 Dev is not on this board.

**Editing, Artificial Analysis.** On the all-models editing board, Ideogram 4.6 (High) is Elo 1088 ±13 (1075–1101), 4,719 samples, released Nov 2026, priced at $220/1k ([board](https://artificialanalysis.ai/image/leaderboard/editing)). That date and price are the hosted tier from before the 9 December open weights. On the open-weights editing board, the top rows fetched were H3-Image 1131, Fibo 2.0 1089, Qwen-Image-2.1 1082, FLUX 3 Image Klein 1066 ±12 (1054–1078). Ideogram 4.6 Dev and Ideogram 4.0 were not in those top rows ([open-weights editing](https://artificialanalysis.ai/image/leaderboard/editing/open-weights)).

**Multi-step identity drift, Rapidata / benchmark.ai**, updated 2026-12-10 ([board](https://www.benchmark.ai/multi-step-image-edit)). The row is named "Ideogram 4.6 (Precise Edit, High Quality)", score 1818 ±27. FLUX 3 Image is 4th at 1643 ±23. The page describes 199 photographs, five-edit chains, human face-similarity after step 5. Ideogram's README states this row was the hosted Precise Edit mode at High Quality, and the product page says the open weights omit the proprietary extras in Precise Edit mode ([4.6 Dev page](https://ideogram.ai/models/4.6-dev/), [README benchmark section](https://github.com/ideogram-oss/ideogram4.6/blob/main/README.md)). The score is real and it is not a score for `Ideogram-4.6-dev`. The FLUX row is "FLUX 3 Image", not "FLUX 3 Image Klein".

**Text rendering.** Ideogram's 4.0 README shows Design Arena, ContraLabs typography (vendor-reported 47.9% first place among four models), LMArena, an internal Bradley-Terry, and charts for 7Bench, SpatialGenEval, X-Omni OCR, and Prism. Those charts are images in the repo. This note does not transcribe numbers off the images. No GenAI-Bench row for either release was found in this pass. The DiffusionBear card's own edit reproductions report typography drift at Q4 (`LLEEPY` for a small label) and over-editing versus Ideogram's demo frames. That is the publisher grading their own quant, at 512-class resolution.

Vendor claim, labelled as such: 4.6 Dev is "the frontier of precise editing" and renders in-image text from the prompt ([README](https://github.com/ideogram-oss/ideogram4.6/blob/main/README.md)). The open-weights evidence that would move a Portal seat — a blind board of `Ideogram-4.6-dev` against `flux3-image-klein` and `qwen-image-2.1-turbo` — was not found.

## 6. Editing, and what Portal could expose

4.6 Dev's open release does instruction editing with one or more `--reference-image` inputs. The output size follows the first reference. The prompt describes the change. A second pass uses the previous output as the next reference ([README CLI](https://github.com/ideogram-oss/ideogram4.6/blob/main/README.md), [inference doc](https://github.com/ideogram-oss/ideogram4.6/blob/main/docs/inference.md)). The fetched inference and prompting docs describe reference images and an instruction caption. They do not describe a mask tensor.

4.0's open README is text-to-image. MFLUX's unsupported list includes image-to-image. There is no 4.0 edit surface to wrap.

Portal already exposes instruction editing as `edit_image(image_url, prompt)` on `flux2-klein`, `flux3-klein`, and `qwen-2.1`, one image, no mask (`mflux_mcp.py` lines 112–118 and 301–333). A 4.6 trial would need a new family binary that accepts `--image-paths` the way `mflux-generate-flux3-edit` does. That binary is not in the MFLUX table. Wiring the Ouinche pack would be a new engine, which this module is not.

## 7. Memory against admission

Admission does not reserve a combined budget with inference seats. It estimates the media job, adds 4 GB, and if that exceeds free unified memory it reclaims idle Pipeline residents and refuses when free memory is still short (`_admission.py` lines 207–253). Image work is a subprocess that exits, so the weights do not stay resident after the job (`mflux_mcp.py` lines 17–20). "Co-reside" means during the job, next to whatever reclaim left loaded. The image driver's own note is about 5.5 GB (`config/portal.yaml` lines 3500–3502). There is no Ideogram key, so a call under a new name would be admitted at the 16 GB unknown default, which is the wrong number for every pack below.

| Pack | Disk | What a peak would have to clear | Co-reside with seats? |
| --- | --- | --- | --- |
| 4.6 bf16 official | 38 GB including the 8B encoder, VAE, LoRA | 38 GB of weights before activations. 38+4 = 42 GB free before the job is admitted, if the whole pack is resident | No. That is the `qwen-image` band (40 GB key, line 47), which already exists as a retired tag because it is heavy on 64 GB. |
| 4.6 fp8 official | 21 GB | Vendor: fits a 24 GB GPU. No Apple peak. Diffusers cannot load this pack | Unknown, and not the MLX path. |
| 4.6 nf4 official | 14 GB | CUDA/ROCm only | Not an Apple pack. |
| 4.6 Q4 MLX (Ouinche) | 9.0 GiB core | Publisher: ~6 GB MLX peak at 512×768 with staged load on a 16 GB VM | That staged peak could sit beside the 5.5 GB driver. It is not how MFLUX runs a job, and it was not measured at 1024² or on this machine. |
| 4.0 FP8 (what MFLUX loads) | 26 GB (MFLUX table) | Dual transformer while a guidance schedule is on. SceneWorks, other engine: Q8 peak ~40 GB at 1024² | No, not beside a resident seat. `admit()` would reclaim first. A generation peak was not published by MFLUX. Their 28.7 GB q8 figure is the quantize pass. |
| 4.0 MFLUX q4 | 14 GB | Quantize-pass peak 22.0 GB on an M5 Pro 64 GB. SceneWorks Q4 peak ~28 GB at 1024² | Same pattern as `mflux:z-image` at 30 GB (line 46): it can run after a reclaim on a 64 GB host. It does not stay beside a large seat. 22+4 = 26 GB free is the floor only if generation matches the quantize pass, which is not established. |

`flux3-klein` is admitted at 23+4 = 27 GB and is the quality seat that already edits. A 4.0 q4 job is in that neighbourhood only under the unmeasured assumption above, and it still would not edit.

## If an ignore is overruled

A trial is a roster key plus a measured peak, after MFLUX ships a 4.6 family binary, or after someone points the existing `mflux-generate-ideogram4` at 4.0 on purpose. The files that would change:

- `portal/modules/media/tools/mflux_mcp.py` — one roster key in `MFLUX_MODEL_BIN`, `MFLUX_MODELS`, `MFLUX_DEFAULT_STEPS`, and, for 4.6 only, `MFLUX_EDIT_SUFFIX`. The binary name has to be a real `mflux-generate-*` on `PATH`. JSON captions and the ignored `--steps` flag on the Ideogram 4 CLI do not match `_mflux_cmd` (lines 199–217), which always passes `--steps` and a plain prompt.
- `portal/modules/media/tools/_admission.py` — an explicit `mflux:` key. Shipping the 16 GB unknown default would under-admit every pack in the table above.
- `config/portal.yaml` — the image-variant system prompt at lines 3525–3528, which is the list the workspace is told to pick from. The module toggle and the `portal-mflux` fleet entry are already there and would stay. `./launch.sh sync-config` would then regenerate the derived workspace files. That command is orchestrator-side. This lane does not run it.

No other repo file needs a change for a research verdict. The weights stay gated, so a trial also needs an operator Hugging Face token in the mflux environment. 4.0's licence is non-commercial only. 4.6's licence allows a personal non-commercial stack and does not allow a programmatic Model Service.

## UNPROVEN

- No weight was loaded and no image was generated on this Mac. Every peak above is someone else's measurement or a disk size.
- The installed mflux build under `~/.portal5/mflux` was not read, so it is unverified that this host's CLI even has `mflux-generate-ideogram4`.
- 4.6 generation peak at 1024² on arm64, in MFLUX's load pattern, does not exist as a published number.
- 4.0 generation peak under `V4_DEFAULT_20` (both CFG branches) on 64 GB Apple silicon was not found. The 22.0 / 28.7 GB figures are quantization, not generation.
- Whether the Rapidata row survives that board's "Open weights" filter was not checked. The row that was fetched is named Precise Edit, High Quality.
- Text-rendering rank of the open checkpoints against `qwen-image-2.1-turbo` on a blind board. GenAI-Bench had no row in this pass.
- The 4.6 VAE family name. The architecture note does not say FLUX.2. The channel count and 8× downsample match 4.0's FLUX.2 VAE.
- Masked inpainting. Absent from the 4.6 inference doc that was fetched, which is not a proof that no mask code exists in the repo.
