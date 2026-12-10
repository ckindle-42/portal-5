# Landscape second pass — 2026-12-10 (coverage-first, 90-day window)

Window: **2026-09-11 → 2026-12-10**. Pages fetched **2026-12-10**. This pass exists because
`docs/research/LANDSCAPE_20261210.md` (the five-day sweep) gave every non-model area one "ignore"
line and missed Ideogram 4.6 Dev. Its job is **coverage**: prove each area was searched, name what
was found, and rank it.

Nothing here was run. No weights downloaded. No live calls. Every external claim carries a URL;
every claim about this repo carries `file:line`. Ideogram is listed, not researched (separate lane).

Sections were committed as they were completed; the coverage table has one row per area and the
ranked shortlist covers every item the sweep turned up.

## Verdict in one paragraph

**Twenty-seven coverage rows** over 2026-09-11 → 2026-12-10: the twenty-two areas the brief names
plus `council`, `media`, `general`, `orchestration` and `security_redteam`, each searched and each
showing the sources checked. **Two adopt** (one host patch — Zeek 9.0.2 — and one image pin —
OpenSCAD), **thirteen trial**, and the rest ignore with the criterion named. The single most consequential finding is not a model: it is that the detection module
runs **pySigma 1.5.1** while upstream is **2.4.0**, and the 2.x line carried two
Jinja-sandbox-escape-to-RCE advisories that Portal's agent-fed Sigma conversion is the exact
shape of input those advisories describe. The second is that Portal's ATT&CK catalog has no
version stamp and was last committed **2026-07-22**, before ATT&CK v19.2 and v20. Every seated
model stays: nothing that fits 64 GB beat one on an opened board in the window.

## Top trials for operator review (max 10)

| # | Trial | Cost | What it would prove |
| --- | --- | --- | --- |
| 1 | pySigma 2.1.2 → 2.4.0 in the detection module | backend-plugin compat, rule + pipeline corpus run, no schema change | Whether the module can leave a 1.x line that carried two sandbox-escape advisories, and whether 1.5.1 is even affected |
| 2 | MITRE catalog refresh + `version`/`last_modified` stamp | one script run, two JSON edits, one field read by `mitre_technique_lookup` | That a v20 technique resolves instead of returning "not found", and that the next sweep can prove freshness |
| 3 | PaddleOCR-VL-1.8 (mlx-vlm) as the OCR engine | host job + ~2 GB admission key; page images already produced by `ocr_pdf` | Word recall and seconds per page against Tesseract on Portal's own PDFs, not 10 Wikisource scans |
| 4 | build123d 0.14.0 + pinned OpenSCAD tag | `None`→empty-shape audit of three emitters, CAD image rebuild | That rendering survives the breaking change, and that sheet metal/flat pattern is usable |
| 5 | Graphiti as a new memory MCP | one host MCP server + an extractor seat; embedded store, no graph DB | That "what was true in Q1" is answerable over real casefiles where `:8920` cannot |
| 6 | SeedVR2 upscale tool on `:8933` | one roster key, one binary mapping, one admission entry, licence read | Upscale-vs-regenerate quality and time on a 512 px render |
| 7 | ASR A/B: Cohere Transcribe 2 (already in mlx-audio 0.6.10) vs TranscribePsy2 0.6B vs Parakeet v3 | a 30-file corpus pass; TranscribePsy2 needs a non-MLX runtime | Which ASR the diarized path should carry, on Portal's audio |
| 8 | mflux 0.24 peak-RAM re-read for `flux3-klein` / `qwen-2.1` / `z-image` | four live peak reads, no code unless numbers move | Whether the 23.0 / 26.0 / 30.0 GB admission keys false-refuse after the row-strip VAE change |
| 9 | YARA-X behind `compile_yara` / `scan_yara` | engine swap, rule-corpus run | Rule compatibility and scan behaviour on the committed corpus |
| 10 | Higgs Audio v3 as the clone engine | new loader path + control-token schema in `tts_mcp` | Clone quality and language coverage against the seated v2 |

## Step 1 — incumbent inventory (read at HEAD `8391abe05`)

The table below is the list the sweep was checked against; every row carries the file it was
read from.

| Area | What Portal runs today | Where it is declared |
| --- | --- | --- |
| image | `mflux` ≥0.24.0, per-family `mflux-generate-*` CLIs on the host MLX layer; roster `flux2-klein` (default), `flux3-klein`, `qwen-2.1`, `z-image`; legacy `schnell` / `dev` / `qwen-image` pass through by tag | `portal/modules/media/tools/mflux_mcp.py:3,83-90,105` |
| image (memory) | admission keys `mflux:flux2-klein` 18.0 GB, `mflux:flux3-klein` 23.0, `mflux:z-image` 30.0, `mflux:qwen-2.1` 26.0 | `portal/modules/media/tools/_admission.py:42-56` |
| video | `ltx-2-mlx` CLI, LTX-2.5 q4 packs, `--distilled --low-ram`; opt-in `mlx-video` Wan2.2-TI2V-5B fallback | `portal/modules/media/tools/video_mlx_mcp.py:1-17`; `_admission.py:59-65` |
| music | ACE-Step 1.5 **XL-Turbo** DiT (`acestep-v15-xl-turbo`) + `acestep-5Hz-lm-1.7B` planner, MiniMax-Music3 8-bit fallback | `portal/modules/media/tools/music_mcp.py:48-51`; `music_worker.py:65-89`; `_admission.py:32-37` |
| speech TTS | `mlx-audio` (lock 0.6.10): Kokoro-82M bf16, Qwen3-TTS-12Hz-1.7B CustomVoice-8bit and VoiceDesign-8bit, Higgs Audio **v2** 3B q8 for cloning | `scripts/mlx-speech.py:79-100`; `pyproject.toml:157`; `uv.lock:3765-3766` |
| transcription | Parakeet-TDT-0.6B-v3 (word timestamps) + Sortformer 4spk diarization; Qwen3-ASR-1.7B-8bit on the speech service | `scripts/mlx-transcribe.py:95,103`; `scripts/mlx-speech.py:102` |
| OCR | Tesseract (`tesseract-ocr`) + PyMuPDF in `Dockerfile.mcp.ocr`; module `ocr` **disabled** by default | `Dockerfile.mcp.ocr:6-12`; `config/portal.yaml` `modules.ocr.enabled: false` |
| documents | Docling 2.156.0 (lock), python-docx/pptx, openpyxl, pdfplumber, markdown | `Dockerfile.mcp:44-52`; `pyproject.toml:130`; `uv.lock:1572-1573` |
| RAG / retrieval | LanceDB 0.42.1, EmbeddingGemma 2 on `:8946` (768d) + Qwen3-VL reranker `:8942`, Docling `HybridChunker` | `uv.lock:2819-2821`; `portal/platform/retrieval/embedding.py:5-21`; `portal/platform/retrieval/fusion.py:27` |
| memory | `mcp-memory` on `:8920`; LanceDB (bully ORG projection), DuckDB for hunt R2 | `pyproject.toml:136-138,197`; `config/portal.yaml` `mcp_fleet` |
| research / browser | SearXNG (`searxng/searxng:latest`, compose line 803) + Brave optional; **obscura** Rust browser at pin `14da23dd` | `deploy/portal-5/docker-compose.yml:803`; `deploy/browser-mcp/Dockerfile:14-21` |
| coding / agents | opencode + `pi` LoRA profiles on the coding seat; `mcp-server-git`; context7 MCP | `config/backends.yaml` `:opencode` / `:pi` profiles; `config/portal.yaml` `mcp_fleet` `git`, `context7` |
| security / detection | pySigma 1.5.1 + backends (splunk/elasticsearch/kusto/sqlite); YARA via **yara-python 4.5.4**; Splunk-backed lab SIEM | `pyproject.toml:72-80`; `portal/modules/detection/tools/detection_mcp.py:50-52,98-124`; `uv.lock:5760,8619` |
| icsot | scapy 2.8.0 (`scapy.contrib.modbus`) passive dissection | `portal/modules/icsot/tools/icsot_mcp.py:69-71`; `pyproject.toml:69` |
| vulnintel | NVD 2.0, FIRST EPSS, CISA KEV, CISA ICS advisories XML, OSV, ThreatFox, GreyNoise APIs | `portal/modules/vulnintel/tools/vulnintel_mcp.py:53-61` |
| MITRE | `portal-mitre` MCP `:8929` (host-native) | `config/portal.yaml` `mcp_fleet` `mitre` |
| compliance | OSCAL **1.2.3** exporter, NERC source sync, `compliance-trestle` not used | `portal/modules/compliance/core/oscal_export.py:1-12` |
| data | DuckDB 2.0.1 via `data_mcp` (`:8939`) | `uv.lock:1738-1739`; `portal/modules/data/tools/data_mcp.py:89-96` |
| CAD | build123d 0.13.0 (+`build123d-mcp`), OpenSCAD 2026.11.16 (`--backend=manifold`), trimesh/pyrender | `Dockerfile.cad:40-59`; `uv.lock:397`; `pyproject.toml:92-107` |
| netforensics | `netforensics_mcp` `:8941`, subprocess-driven host tooling | `portal/modules/netforensics/tools/netforensics_mcp.py:10-25` |
| binresearch | Kali-rolling toolchain image (ropper, filebytes built from source) | `Dockerfile.binresearch:10-27` |
| pipeline / engines | oMLX 0.8.5 + Ollama 0.40.x (weekly stable-only autoupdate), MCP Python SDK 2.3.0, Open WebUI v0.14.0 | `scripts/engine_autoupdate.py`; `uv.lock:3544`; `deploy/portal-5/Dockerfile.openwebui:8` |
| seats | `Qwen4-35B-A3B-oQ4e-mtp` (hunt/security), `Qwen3.8-27B-oQ4e-mtp` (coding), `Qwen3.6-35B-A3B` MLX-4bit (general/deep, compliance reading), `gemma-4-E4B-it-OBLITERATED` (router), `NVIDIA-Nemotron-3.5-Lightning-30B-A3B` (daily), `granite4.1:8b` (tools), `Foundation-Sec-8B-Reasoning` + `VulnLLM-R-7B`, `Inkling-2-Mini(-abliterated)` | `config/backends.yaml:22-350,817-960`; `config/portal.yaml` workspace `model_hint`s |

## Step 2/3 — per-area sweep and coverage

Each area lists the sources opened, what was found inside the window, and the verdict. The
coverage table at the end of this section is the one-row-per-area proof.

## Area 1 — Image generation

**Sources checked:** [mflux releases](https://github.com/mflux-community/mflux/releases) ·
[mflux README model table](https://github.com/mflux-community/mflux/blob/main/README.md) ·
[mflux PR list](https://github.com/mflux-community/mflux/pulls) ·
[BFL blog FLUX 3.1](https://bfl.ai/blog/flux-3-1) ·
[BFL models page](https://bfl.ai/models) ·
[HF black-forest-labs org](https://huggingface.co/black-forest-labs) ·
[Minutes of AI release tracker](https://minutesofai.com/model-tracker/releases) ·
[Qwen-Image 3 open-weights check](https://reapi.ai/blog/is-qwen-image-3-open-source) ·
[Qwen-Image 3.0 announcement](https://www.alibabacloud.com/blog/qwen-image-3-0-rich-content-authentic-details-deep-knowledge_603385) ·
[HF tencent/HunyuanImage-3.0](https://huggingface.co/tencent/HunyuanImage-3.0) ·
[EastFrontier image model version list](https://intelligence.eastfrontier.com/models/versions?universe=Image+Generation) ·
[Fello AI Qwen image roundup](https://felloai.com/qwen-image-generator/) ·
Ideogram 4.0 / 4.6 Dev: **listed only, not researched** (separate lane, as instructed).

**Found in window (2026-09-11 → 2026-12-10):**

- **MFLUX 0.24.0 — 2026-10-27.** New families in the CLI Portal already wraps: FIBO 2 (Bria, 8.1B + 4B TE, JSON-caption native, Edit Turbo 4 steps), MOSS-Image (4.9B + 9B TE, Qwen3.5 encoder, EN/ZH text), Iris-3B (3B, pixel-space, no VAE, 4-step turbo), Anima (2B anime). Also: bf16 **row-strip VAE decode** cutting decode memory from 7–14 GB to ~1.6 GB at 1024² for FLUX 3 / FLUX.2 Klein / ERNIE-Image / Z-Image / Lens / Ideogram 4; `--small-text-encoder` for qwen-2.1 (17.5 GB → 2.1 GB download) and flux2; `--small-decoder` for FLUX.2 klein. Honest scope note: Portal's lock is mflux ≥0.24 and `mflux_mcp.py:3` says it targets 0.24, so **0.24's engine features are already reachable**, but two of them touch measured admission numbers — see shortlist.
- **No mflux release after 0.24.0 through 2026-12-10.** Latest tag fetched is still `v.0.24.0` (2026-10-27); the next release is unshipped (PR #1021 "compile_predict", merged 2026-11-25, "in no release yet" per [mlx-teacache ROADMAP](https://github.com/IonDen/mlx-teacache/blob/main/ROADMAP.md)).
- **FLUX 3.1 Image — 2026-12-03, closed.** "There are no open weights for FLUX 3.1 Image" ([OpenTools](https://opentools.ai/news/flux-3-1-image-pricing-api-guide)); BFL offers licensed weights via sales only. **Ignore** (cloud/API-only) under addendum rule 1.
- **FLUX 3 Image Klein** (open, 5.6B, 15 Oct) is already Portal's `flux3-klein`. **Keep.**
- **Qwen-Image-2.1 / 2.1-Turbo** (20 Sep / 9 Oct) open under the **Qwen Research License (non-commercial)**; 7.1B. Portal's `qwen-2.1` roster key is this model. **Keep**; licence note goes in OPEN/RISK.
- **Qwen-Image-3.0 / 3.0-Pro** — hosted only, no weights ([reapi.ai](https://reapi.ai/blog/is-qwen-image-3-open-source)). **Ignore** (cloud-only).
- **HunyuanImage-3.0 / Instruct-Distil** — open since 2025-09-28 / 2026-01-26, no in-window release; **Hy-Image-3.5-preview** (22 Sep) is closed weights. **Ignore** (nothing new to run; 3.0 is a 2025 item and not obviously better than seated roster on any opened number).
- **SeedVR2 upscaling is in MFLUX and not reachable from Portal** (3B / 7B, `mflux-generate-seedvr2`, listed in the README table as "Best upscaling model"). Portal's mflux MCP roster (`mflux_mcp.py:105`) has no upscale key and no tool. This is a **new capability**, not a new model — see New module candidates.

**Verdict summary:** 1 trial (admission re-measure after the 0.24 VAE change), 1 new-capability candidate (SeedVR2 upscale), rest ignore/keep.

## Area 2 — Video generation

**Sources checked:** [dgrauet/ltx-2-mlx releases](https://github.com/dgrauet/ltx-2-mlx/releases) ·
[ltx-2-mlx README](https://github.com/dgrauet/ltx-2-mlx) ·
[ltx-2-mlx CHANGELOG](https://github.com/dgrauet/ltx-2-mlx/blob/main/CHANGELOG.md) ·
[HF dgrauet/ltx-2.5-mlx](https://huggingface.co/dgrauet/ltx-2.5-mlx) ·
[BFL models page (FLUX 3 Video = API)](https://bfl.ai/models).

**Found in window:** `ltx-2-mlx` **0.18.0 (2026-10-22)** is the latest tag on 2026-12-10. In-window items it brought: `--refine-audio` on `generate --two-stage`, `a2v --dfr`, `retake`/`extend` on 2.5, DFR spatial-epilogue tiling (~2× faster at 1536×1024), and the removal of `keyframe` (superseded by `--image ... guide`). Portal's video MCP runs `--distilled --low-ram` on 2.5 q4 (`video_mlx_mcp.py:1-17`), so none of the in-window additions is a roster change; the useful ones (retake/extend/a2v) are **features Portal does not expose as tools**. Wan 2.2-TI2V-5B stays the fallback (`_admission.py:64-65`); no newer MLX Wan port was opened. FLUX 3 Video is API-only.

**The other video families (checked, nothing newer to take):** Wan **3.0 is closed** — "no Wan 3.0
weights, code or license" in the Wan-AI HF org on 2026-10-13, and the open line stops at **Wan
2.2** (Apache-2.0, TI2V-5B is Portal's fallback) ([cinemadrop, updated 2026-11-30](https://www.cinemadrop.com/blog/open-source-ai-video-generator);
[inferencehub, 2026-12-05](https://inferencehub.org/blog/chinese-open-weight-models-guide-end-of-2026)).
**HunyuanVideo** has no open 2.0: the newest open checkpoint is **1.5 (2025-11-20, 8.3B, Tencent
Hunyuan Community licence that excludes the EU/UK/South Korea)**. **MiniMax H3** (33B, Aug 2026)
is open-weight but its licence excludes the US, EU, UK and South Korea. **MAGI-2 Preview** (114B)
needs ~8 Hopper GPUs. **LongCat-Video** (Meituan, 13.6B, MIT) is the one permissively licensed
alternative, and no MLX port of it was found. `mlx-video` (rapid-mlx) serves Wan 2.2 and
HunyuanVideo 1.5 on Apple Silicon ([rapidmlx](https://rapidmlx.com/docs/models/families/video)),
which is the integration path if either is ever added.

**Verdict summary:** nothing to adopt as a model; `retake` / `extend` are candidate *tool* additions.

## Area 3 — Music / audio generation

**Sources checked:** [ACE-Step 1.5 GitHub](https://github.com/ACE-Music/ACE-Step-1.5/) ·
[HF ACE-Music/Ace-Step1.5](https://huggingface.co/ACE-Music/Ace-Step1.5) ·
[AlphaSignal 2026-11-14](https://alphasignal.ai/model/ace-studio-s-ace-step-1-5-generates-full-songs-in-under-2-seconds-locally) ·
[RaoMusic review 2026-11-04](https://www.raomusic.com/blog/ace-step-1-5) ·
[nagiworld hands-on 2026-11-25](https://nagiworld.com/2026/11/26/ace-step-15/).

**Found in window:** no new ACE-Step *model* was released in the window; the **XL (4B DiT) line** (2026-04-02) and the **4B LM planner** pre-date it but are the newest parts, and Portal already runs `acestep-v15-xl-turbo` with the **1.7B** LM (`music_mcp.py:50-51`). The model card's own VRAM table says ≥24 GB VRAM pairs with `acestep-5Hz-lm-4B` "best quality, all models fit without offload" ([ACE-Step README](https://github.com/ACE-Music/ACE-Step-1.5/)); on a 64 GB unified-memory host the 4B planner is a one-env-var experiment (`MUSIC_ACE_LM`). Licence disagreement is unresolved upstream: the GitHub repo and card say MIT, AlphaSignal reported Apache-2.0, and the card had no LICENSE file as of 2026-11-26 ([nagiworld](https://nagiworld.com/2026/11/26/ace-step-15/)). No Stable Audio Open / YuE / DiffRhythm successor in the window was opened by a primary page in this pass.

**The other music families (checked, one material item):** **YuE2 (2026-09-09)** is the
newest frontier open-weight song model and the only one with a *symbolic* plan a person or agent
can edit: one AR–NAR Mixture-of-Transformers writes a readable score, then flow-matches audio; on
WildSongBench it reports 6.73 SongBench Global (6.96 best-of-8), above all evaluated public
baselines, and it does zero-shot covers and conversational music editing with the same checkpoint
([repo](https://github.com/multimodal-art-projection/YuE), [arXiv 2609.33757](https://arxiv.org/abs/2609.33757)).
Its **weights are CC BY-NC 4.0** (companies need a separate licence) and its documented runtime is
a 24 GB NVIDIA GPU — no MLX port found. **DiffRhythm 2** and **HeartMuLa-oss-3B** are Apache-2.0
full-song models, **Stable Audio 3 / Open** are Stability Community (sub-$1M revenue), **MiniMax
Music 3** is Portal's existing fallback ([creativeainews, 2026-10-14](https://www.creativeainews.com/articles/best-open-source-ai-music-models-2026/);
[raomusic, 2026-12-04](https://www.raomusic.com/blog/best-open-source-ai-music-generator)). No new
ACE-Step checkpoint and no new MiniMax music release in the window.

**Verdict summary:** 1 cheap trial (LM 1.7B → 4B), 1 capability trial (YuE2's editable score —
see the shortlist), everything else keep.

## Area 4 — Speech TTS

**Sources checked:** [mlx-audio releases](https://github.com/Neywa-Labs/mlx-audio/releases) ·
[mlx-audio README model table](https://github.com/Neywa-Labs/mlx-audio) ·
[DeepWiki TTS architecture table](https://deepwiki.com/Blaizzy/mlx-audio/3-tts-model-architectures) ·
Portal's own roster `scripts/mlx-speech.py:79-100`.

**Found in window:** `mlx-audio` **0.6.4 → 0.6.10** (2026-11-02 → 2026-12-07). Portal's lock is already **0.6.10** (`uv.lock:3765-3766`) — newest — so nothing to bump. The models the 0.6 line added that Portal does *not* load: **Higgs Audio v3** (4B, 100 languages, inline emotion/style/prosody control tokens, zero-shot cloning), **OmniVoice** (0.6B Qwen3 backbone, 646+ languages, nonverbal tags), **Chatterbox Turbo** (mlx-audio fix 0.6.7/0.6.10), **ZONOS3-Mini** (27 voices, 44.1 kHz), **MOSS-TTS** (8B / 1.7B). Portal clones with **Higgs Audio v2** by default (`mlx-speech.py:100`). Higgs v3 is the same family one generation on, with inline control tokens Portal's `tts_mcp` does not model.

**Verdict summary:** 1 trial (Higgs v3 as the clone engine behind an env switch), nothing else.

## Area 5 — Transcription / ASR

**Sources checked:** [Open ASR Leaderboard mirror via Fermion 2026-11-13](https://www.fermionresearch.com/speech/best-open-source-speech-to-text-model/) ·
[Inference Tribune 2026-11-18](https://inferencetribune.com/story/self-hosted-speech-to-text-on-prem-in-2026-parakeet-qwen3-asr-or-whisper-and-how) ·
[gpuwerk DGX Spark 2026-11-07](https://gpuwerk.com/dgx-spark/guides/speech-to-text-on-dgx-spark/) ·
[HF blog TranscribePsy2 2026-12-10](https://huggingface.co/blog/qvac/transcribepsy2) ·
[NVIDIA NeMo checkpoint table](https://docs.nvidia.com/nemo/speech/nightly/asr/asr_checkpoints.html) ·
[mlx-audio releases (Cohere Transcribe 2 added 0.6.10)](https://github.com/Neywa-Labs/mlx-audio/releases/tag/v0.6.10).

**Found in window:**
- **TranscribePsy2 (Tether AI / QVAC), 2026-12-10** — 0.6B, 25 European languages, Apache-2.0, GGUF 16→4-bit, "19% fewer errors in English and 17% fewer in the multilingual track" than Parakeet-TDT-0.6B-v3 on all 25 Open ASR Leaderboard sets ([HF blog](https://huggingface.co/blog/qvac/transcribepsy2)). Same size and speed class as Portal's Parakeet seat → a drop-in A/B on `:8924`. MLX path not listed (GGUF + NeMo); that is the trial's cost.
- **Cohere Transcribe 2 / Nano** added to mlx-audio 0.6.10 (2026-12-07) — Portal's installed version can already load it; 14 languages, ~5.42% mean WER on the nine-set board vs Parakeet v3 6.34% ([Inference Tribune table](https://inferencetribune.com/story/self-hosted-speech-to-text-on-prem-in-2026-parakeet-qwen3-asr-or-whisper-and-how)).
- **Qwen3-ASR-1.7B** is already on the speech service (`mlx-speech.py:102`); on the 2026-09-25 snapshot it is the best open English average after Hojo (4.43%).
- **Whisper large-v3-turbo (1.6 GB, MIT)**: Portal's non-Apple fallback is `faster-whisper` 1.2.1 for transcription only. Not a change.

**Verdict summary:** 1 trial (TranscribePsy2 or Cohere Transcribe 2 as the diarized path's ASR), keep the rest.

## Area 6 — OCR

**Sources checked:** [mlx-vlm PaddleOCR-VL README](https://github.com/Blaizzy/mlx-vlm/blob/main/mlx_vlm/models/paddleocr_vl/README.md) ·
[mlx-community/PaddleOCR-VL-1.8-bf16 card (measured on M4 Pro 64 GB)](https://huggingface.co/mlx-community/PaddleOCR-VL-1.8-bf16) ·
[mlx-vlm DOTS OCR README](https://github.com/Blaizzy/mlx-vlm/blob/main/mlx_vlm/models/dots_ocr/README.md) ·
[mlx-vlm DeepSeek-OCR README](https://github.com/Blaizzy/mlx-vlm/blob/main/mlx_vlm/models/deepseekocr/README.md) ·
[brasspage "MLX OCR: 6 models on 10 scanned pages" (2026-11-15)](https://brasspage.com/mlx-ocr/) ·
[arXiv 2611.04874 OCR survey (2026-11-03)](https://arxiv.org/html/2611.04874) ·
[RankShift (2026-11-07)](https://doi.org/10.48550/arxiv.2611.10679) ·
[ParseBench-2 (2026-11-12)](https://doi.org/10.48550/arxiv.2611.17400).

**Found in window:** no *new* OCR checkpoint was released inside the window; what changed is that the **0.9B–3B VLM parsers became first-class MLX citizens** and were measured on this exact class of machine. PaddleOCR-VL-1.8 (same architecture as 1.5/1.6) has bf16/8/6/5/4-bit MLX conversions; the converter's own card reports, on an M4 Pro 64 GB, 4-bit at **0.70 GB weights / 1.9 GB peak RAM / 500 tok/s**, with only two line-break differences on a dense page versus the fp32 reference. brasspage's independent 10-page test puts PaddleOCR-VL-1.6 (4-bit) at **1,942/1,955 words in 20 s**, against **Tesseract 5.5.4 at 1,878/1,955 in 35 s**; GLM-OCR found 1,953 words.

**Why it matters here:** Portal's OCR server is `tesseract-ocr` + PyMuPDF (`Dockerfile.mcp.ocr:6-12`) and the module ships **disabled** (`config/portal.yaml` `modules.ocr.enabled: false`, line 53); the same class of work is why the documents/RAG path carries Docling's layout model instead. A 0.9B MLX parser is a drop-in host service of the same shape as `eg2-embedding` / `vl-retrieval`.

**Verdict:** **trial** — replace the Tesseract engine (or add a second engine) with PaddleOCR-VL-1.8 via `mlx-vlm`, behind the existing `ocr` module toggle. Cost: a host job or a models-service container with `mlx-vlm` (already pinned `>=0.6.17`, `pyproject.toml:147`), a new admission key (~2 GB), and a page-image path `ocr_pdf` already has via PyMuPDF. Licence: Apache-2.0 on the PaddleOCR upstream (the mlx-vlm round-up lists the model copies as MIT or Apache-2.0, so read the card of the exact repo).

## Area 7 — Documents (parsing / generation)

**Sources checked:** [Docling releases](https://github.com/docling-project/docling/releases) ·
[HF/gpujournal Granite Docling V2 entry (2026-11-30)](https://gpujournal.ai/models) ·
[ai-opensource model list, Granite Docling V2 (2026-11-23)](https://ai-opensource.com/models/) ·
[ParseBench-2 (severity-aware, 44 parser configurations)](https://doi.org/10.48550/arxiv.2611.17400).

**Found in window:** Docling **2.157.0** (2026-12-08) is one patch above Portal's lock (2.156.0, `uv.lock:1572`); its bullets (form-field classifier, wikitext XML, xlsx number formats, multi-level chart categories) are the same set the 2026-12-10 sweep already called inert for the compliance extractor gap. The material new artefact is **Granite Docling V2 (2B, Apache-2.0, 2026-11-23/30)** — IBM's small document-parsing VLM, ~1.85 GB at its smallest variant. Portal's extraction path is Docling's layout/TableFormer models plus Python post-processing; a 2B end-to-end parser is a different trade (fewer moving parts, one model, worse table fidelity on some boards per ParseBench-2's severity findings, which put the best *parser* at 90.1 vs the best *direct vision model* at 85.7).

**Verdict:** **trial** Granite Docling V2 only against a real compliance-corpus page sample, because the cost is a second extraction path and the incumbent Docling pipeline is the one the RAG chunker is tuned to (`portal/platform/retrieval/chunking.py`, `HybridChunker`). **Keep** Docling 2.156/2.157.

## Area 8 — RAG / embedding / rerank

**Sources checked:** [MTEB models list](https://leaderboard.mteb.org/models) ·
[gpuwerk 18-open-model MTEB table (2026-11-07)](https://gpuwerk.com/blog/best-open-embedding-models/) ·
[maximem embedding roundup (updated 2026-11-23)](https://www.maximem.ai/blog/best-embedding-models-2026) ·
[llminfo MTEB(eng,v2)](https://llminfo.org/benchmarks/mteb-eng-v2) ·
[Benchmark Almanac MTEB (2026-12-09)](https://www.benchmarkalmanac.com/benchmarks/mteb/) ·
[ai-opensource: Nemotron 3.5 Embed / Rerank (2026-10-20)](https://ai-opensource.com/models/).

**Found in window:** **Nemotron-3.5-Embed** (1.55B–8.38B, text **and image documents**, OpenMDW-1.1, 2026-10-20) and **Nemotron-3.5-Rerank 8B** (2026-10-20); **opensearch-neural-embed-v1** (598M, Apache-2.0, 2026-11-06, 6th on MTEB English v2); Qwen3-Embedding-8B moved to **1st on RTEB** (only model scored on all 30 tasks, nDCG@10 0.6937) on the 2026-11-23 check. Independent MTEB numbers also put **EmbeddingGemma 2 below EmbeddingGemma 300M on text retrieval** (0.5133 vs 0.5569 English retrieval; 60th vs 35th English v2) despite Google's card claiming otherwise — Portal's platform embedder is EG2 (`portal/platform/retrieval/embedding.py:5-21`).

**Verdict:** **ignore** for a swap in this pass — a new 768-d-family embedder means a full reindex of LanceDB and re-tuning the fusion knee (`fusion.py:27`, τ=0.88 measured for EG2). **Trial** only if the operator wants the EG2-vs-Qwen3-Embedding-0.6B text-retrieval regression investigated; the cheapest experiment is a 1k-query slice, not a cutover. **Keep** EG2 + Qwen3-VL reranker; the EG2 MTEB finding is a *risk note* for the existing seat, not a new item.

## Area 9 — Memory

**Sources checked:** [Graphiti releases](https://github.com/getzep/graphiti/releases) ·
[SOTA mem0/Zep/Letta comparison (2026-11-07)](https://sota.cc/compare/mem0-vs-zep-vs-letta/) ·
[Memorinth comparison (2026-11-17)](https://memorinth.app/blog/mem0-vs-zep-vs-letta) ·
[ainomam self-host guide (2026-11-20)](https://www.ainomam.com/post/agent-memory-self-host-mem0-letta-graphiti) ·
[agentskills memory-MCP survey (2026-11-26)](https://agentskills.codes/blog/best-memory-mcp-servers-for-claude-code-2026) ·
[ainave code trace (2026-11-28)](https://ainave.com/blog/agent-memory).

**Found in window:** **Graphiti 0.32.1 (2026-11-24)** — "Relate driver, concurrent ingestion, group isolation, and **Kuzu removal**"; the Relate driver is an **embedded** graph store that runs inside the Python process with no server (`pip install graphiti-core`, 0.40 MB wheel). Its MCP server tag **mcp-v1.1.5** also landed 2026-11-24, with `add_memory`, `search_memory_facts` (`valid_at`/`invalid_at`), `search_nodes`, `summarize_saga`. **mem0ai 2.2.1** (2026-09-25) needs a vector store (Qdrant default). **Letta** moved to `letta-code` (v0.34.71, 2026-11) with git-backed Markdown MemFS; the old V1 server is retired.

**Portal today:** `portal/platform/memory/memory_mcp.py` on `:8920`, backed by LanceDB plus DuckDB for hunt state (`pyproject.toml:136-138,197`). There is no temporal fact model.

**Verdict:** **trial** Graphiti as a *new* module (bi-temporal facts, embedded store, MCP surface already built) — see New module candidates. **Ignore** mem0 (needs a second service for no capability Portal lacks) and Letta (a whole agent harness, not a memory store).

## Area 10 — Research / browser

**Sources checked:** [Obscura comparison and version (v0.2.7, 2026-11-13)](https://www.jonlabs.ch/blog/comparatif-browser-agents-ia) ·
[Crawl4AI CHANGELOG 0.9.6](https://github.com/unclecode/crawl4ai/blob/main/CHANGELOG.md) ·
[Firecrawl changelog / November newsletter](https://www.firecrawl.dev/blog/lfg-newsletter-no-1) ·
[SearXNG releases page (none published)](https://github.com/searxng/searxng/releases).

**Found in window:** **Obscura v0.2.7 (2026-11-13)**, Apache-2.0, 57 MB image, 30 MB RAM, CDP+MCP; Portal pins commit `14da23dd` (`deploy/browser-mcp/Dockerfile:15`) and the Dockerfile says only "bump OBSCURA_REF deliberately". Because the pin is a commit and not a tag, **whether the pin predates v0.2.7 cannot be read from the tree** — an honest gap for the orchestrator to close with `git ls-remote`/`git describe` on `h4ckf0r0day/obscura`. **Crawl4AI 0.9.6 (2026-11-20)** closed 11 coordinated advisories (SSRF via userinfo, shared browser context between callers, ReDoS bypass, Brotli CVE-2026-111497, etc.) — a reason **not** to adopt Crawl4AI casually, and a reason its self-hosted image needs ≥0.9.6 if ever used. **Firecrawl Local (2026-11-18)** — Rust rewrite, vendor claims 37× faster / 230× less memory than self-hosted Firecrawl, "100% open source"; the core Firecrawl repo has historically been AGPL-3.0, so licence must be read before it is considered (search result did not state the licence of the Local build).

**Verdict:** **trial** the Obscura pin bump (cheap, one ARG) once the pin date is known; **ignore** Crawl4AI and Firecrawl Local for now (no capability gap: Portal already has SearXNG + Obscura with `fetch`/`scrape`/CDP).

## Area 11 — Coding / agents / orchestration

**Sources checked:** [opencode CHANGELOG](https://github.com/anomalyco/opencode/blob/dev/CHANGELOG.md) ·
[opencode releases](https://github.com/anomalyco/opencode/releases) ·
[gravity.fast open coding models (2026-11-21)](https://gravity.fast/blog/best-open-source-llm-for-coding/) ·
[ISD open-weight tracker (updated 2026-12-05)](https://isdept.ai/insights/open-weight-models/).

**Found in window:** opencode **v2.4.6 (2026-12-08)** → **v2.5.0 / v2.5.1 (2026-12-09)**: pooled remote MCP connections, `classify` Code Mode tool, stricter `plugin.use` policy (Git/URL plugin allow-rules), audio/video file reading on Gemini routes. Portal exposes opencode and `pi` **LoRA adapter profiles** on the coding seat (`config/backends.yaml:880-888`); the harness version itself is the operator's local install, not a repo pin, so this is an "operator updates the tool" item, not a Portal change. `opencode-native` (Rust TUI, 0.1.0-preview.5, 2026-12-10) is a preview and explicitly untested on macOS. No new ≤64 GB coding model beat the seated Qwen3.8-27B on an opened board: the in-window coding flagships (Kimi K3.1 Pro 2.8T/1,561 GB, DeepSeek V4.1 Flash 552B/510 GB, GLM-5.3 753B/756 GB) do not fit (`KNOWN_LIMITATIONS.md` 64 GB ceiling).

**Verdict:** **ignore** the agent-harness churn (no Portal file changes), **keep** the coding seat, **ignore** the big three on the 64 GB criterion.

## Area 12 — Security / detection / redteam

**Sources checked:** [pySigma releases](https://github.com/SigmaHQ/pySigma/releases) ·
[YARA-X releases](https://github.com/VirusTotal/yara-x/releases) ·
[cybertoolchain YARA-X history](https://cybertoolchain.io/tools/yara-x/) ·
[Cisco Foundation-Sec blog / card / technical report](https://huggingface.co/fdtn-ai/Foundation-Sec-8B-Reasoning) ·
[arXiv 2601.21051 (Foundation-Sec-8B-Reasoning)](https://arxiv.org/html/2601.21051) ·
[RE-wiki AI tool catalog (checked 2026-11-05)](https://initialrise.github.io/REWiki/05-tools/tool-catalog/) ·
[CVE-tools release watch (2026-12-09)](https://cve.tools/tools).

**Found in window:**
- **pySigma 2.x is a major line Portal has not taken.** Portal's lock is **1.5.1** (`uv.lock:5760`) against a floor of `pysigma>=0.11` (`pyproject.toml:72`); upstream is **2.4.0 (2026-12-05)**, with 2.0.x→2.4.0 in the window. Two of those releases are **security fixes**: **2.1.1** closed GHSA-2j5x-hjg8-c64g (**Jinja sandbox escape → command execution** in `QueryTemplateTransformation`/`TemplateFinalizer`) and GHSA-49g2-8x9w-v6rm (**ReDoS in `sigma.matching`**); **2.1.2** closed a second sandbox escape ("arbitrary file write / RCE from untrusted processing pipelines"). Portal calls `SigmaCollection.from_yaml` inside `convert_sigma`/`validate_sigma` (`portal/modules/detection/tools/detection_mcp.py:63-96`) on **user/agent-supplied YAML**. Whether 1.5.1 is affected by the 2.1.x advisories is **unverified** (the advisories are written against 2.x) — this is the single most important item to check in this pass.
- **YARA-X 1.23 → 1.25.0 (2026-11-05 → 2026-11-26)**: ELF/PE constant additions, `dex` module additions, Windows ARM64 builds. Portal compiles with **yara-python 4.5.4** (`detection_mcp.py:98-124`), not YARA-X. YARA-X is VirusTotal's Rust engine and is meant to be rule-compatible.
- **Ghidra 12.2 (2026-10-22)**; **radare2 6.2.4** with official `r2mcp`; **angr 10.0.5 ships a first-party MCP server** (`pip install "angr[llm]"` → `angr-mcp`) — the "only symbolic engine with a first-party agent interface" per the RE wiki. Portal's binresearch is a Kali-rolling container with ropper (`Dockerfile.binresearch`).
- **No newer Foundation-Sec weight**: the newest is **Foundation-Sec-8B-Reasoning (2026-01-28)**, which Portal already seats. CTIBench-based numbers were not re-opened beyond the card.

**Verdict:** **trial** the pySigma 2.x upgrade (highest value: security + a maintained engine line; cost: the `pysigma-backend-*` plugins must also support 2.x, and rule/pipeline behaviour changes) and **trial** YARA-X behind the existing `compile_yara`/`scan_yara` tools. **Trial** `angr-mcp` as a binresearch capability. **Keep** Foundation-Sec.

## Area 13 — Net forensics

**Sources checked:** [zeek releases v9.0.2 (2026-12-02)](https://github.com/zeek/zeek/releases/tag/v9.0.2) ·
[Zeek community announcement 8.0.12/9.0.2](https://community.zeek.org/t/zeek-bugfix-security-releases-8-0-12-and-9-0-2/8112) ·
[Suricata/Snort/Zeek comparison (2026-11-09)](https://shattered.io/ids-vs-ips-suricata-snort-zeek-32-fixes-4-cves-2026/) ·
[cve.tools release watch](https://cve.tools/tools).

**Found in window:** **Zeek 9.0.2 / 8.0.12 (2026-12-02)** — "by far the largest security release we have ever done", including two **CRITICAL** use-after-frees (tunnelled IP fragment key collisions; SMTP BDAT) plus a DCE-RPC evasion fix; the 9.0 line (LTS, 2026-09-17) also adds an Encrypted Client Hello event. **Suricata 8.0.8 (2026-10-29)** fixed 32 vulnerabilities with no CVEs assigned at release, and has a reported NFQUEUE hang. **Snort 2 reached end of life 2026-10-21** (rules stop). Portal's `netforensics_mcp` shells out to host tooling (`netforensics_mcp.py:10-25`) — the tools themselves are host-installed, so this is an operator-patch item, with the Zeek 9.0.2 CRITICALs being the highest priority.

**Verdict:** **adopt** Zeek 9.0.2 (host patch, security-critical, no Portal code change) — record as an operator action, not a repo edit.

## Area 14 — Binary research

**Sources checked:** [Ghidra releases](https://github.com/NationalSecurityAgency/ghidra/releases) ·
[RE-wiki tool catalog](https://initialrise.github.io/REWiki/05-tools/tool-catalog/) ·
[cve.tools](https://cve.tools/tools).

**Found in window:** Ghidra **12.2 (2026-10-22)** adds timeless debugging (beta), structure/union/enum merger, Hexagon + CIP-51 processors. radare2 **6.2.4** with `r2mcp`; angr **10.0.5** with `angr-mcp`. Portal's image is Kali-rolling + ropper; Ghidra/radare2 are not declared as Portal tools but are reachable through the sandbox. **Verdict:** **trial** `angr-mcp` (a capability Portal does not have: symbolic execution + CFG recovery behind an MCP server, BSD-style licence). **Ignore** Ghidra/radare2 as items — no Portal file names them, and the operator's host copies are outside the repo.

## Area 15 — Vulnintel

**Sources checked:** Portal's endpoint list read at `vulnintel_mcp.py:53-61`; [SecSIG framework field guide (2026-11-25)](https://secsig.org/research-library/security-operations/mitre-frameworks-field-guide/).

**Found in window:** none of the seven data sources Portal calls (NVD 2.0, FIRST EPSS, CISA KEV, CISA ICS XML, OSV, ThreatFox, GreyNoise) announced a feed or schema change in an opened page. The framework-level change is **CWE 5.0 (2026-10-28, Schema 8.0, 16 new weaknesses, 3 new views, "some of these updates are breaking changes")** — Portal's CVE→CWE mapping lives in `mitre_mcp`/`detection`, and any CWE id list hardcoded against 4.x would not see CWE 5.0 categories. Not verified: whether Portal validates CWE ids against a bundled list.

**Verdict:** **trial** a CWE 5.0 read of whatever list Portal carries (small, cheap); **keep** all feeds.

## Area 16 — MITRE / ATT&CK / D3FEND

**Sources checked:** [ATT&CK updates Oct-2025 / Apr-2026 index](https://attack.mitre.org/resources/updates/updates-april-2026/) ·
[ATT&CK v18 release](https://github.com/mitre/cti/releases/tag/ATT%26CK-v18.0) ·
[ATT&CK Intelligence View changelog (2026-11-01)](https://mitre.heyshahrukh.me/guide/changelog) ·
[D3FEND changelog](https://d3fend.mitre.org/changelog/) ·
[SecSIG framework guide](https://secsig.org/research-library/security-operations/mitre-frameworks-field-guide/).

**Found in window:** **ATT&CK v20.0 released 2026-10-13** (v19.0 was 2026-04-28 and split Enterprise Defense Evasion into **Stealth** and **Defense Impairment**; v19.2 was 2026-08-05). **D3FEND 1.6.0** (2026-08-31, SPARTA v4.0) is the current ontology; **CWE 5.0** (2026-10-28).

**Portal today:** `portal/modules/security/core/siem/mitre_attack_techniques.json` (697 entries, values are description strings) and `mitre_ics_techniques.json` (97 entries) are **static snapshots with no version stamp**; the enterprise file was last committed **2026-07-22** (git log line above), i.e. it predates ATT&CK **v19.2 (2026-08-05)** and **v20.0 (2026-10-13)**. `scripts/refresh_mitre_ics_catalog.py` re-fetches the rolling `master` STIX bundle for ICS only (`refresh_mitre_ics_catalog.py:22-23`); there is no automatic refresh for the enterprise file. D3FEND reaches Portal only through pySigma's bundled `sigma/data/mitre_d3fend.py`, which is pinned by pysigma 1.5.1.

**Verdict:** **trial** a catalog refresh + a `version`/`last_modified` stamp in both JSONs, so `mitre_technique_lookup` can answer a v20 technique and the next sweep can prove freshness. This is a small code change with a real correctness consequence (a v20-only technique returns "not found" today).

## Area 17 — ICS / OT

**Sources checked:** [NeMo checkpoint table](https://docs.nvidia.com/nemo/speech/nightly/asr/asr_checkpoints.html) (for protocol-adjacent tooling, no ICS item) · Portal `icsot_mcp.py:69-71` · [SecSIG / D3FEND ICS mappings in 1.5.0–1.6.0](https://d3fend.mitre.org/changelog/).

**Found in window:** no new ICS dissector library was opened; `scapy` 2.8.0 is Portal's lock (`uv.lock:6587`) and no newer release exists. D3FEND 1.5.0 added ATT&CK-for-ICS mappings T0800–T0895 and 1.6.0 re-based SPARTA — relevant only if the MITRE refresh above is taken. CISA ICS advisories remain the XML feed Portal already reads.

**Verdict:** **keep**; the only action is inherited from Area 16.

## Area 18 — Compliance

**Sources checked:** [usnistgov/oscal-content releases](https://github.com/usnistgov/oscal-content/releases) ·
[NIST SP 800-53 rev 5.2.0 OSCAL catalog (oscal-version 1.2.3, last-modified 2026-10-22)](https://raw.githubusercontent.com/usnistgov/oscal-content/main/nist.gov/SP800-53/rev5/yaml/NIST_SP-800-53_rev5_catalog.yaml) ·
[compliance-trestle releases (v5.2.2, 2026-12-08)](https://github.com/oscal-compass/compliance-trestle/releases/tag/v5.2.2) ·
[FedRAMP Rev5 2026 guidance](https://www.fedramp.gov/2026/reference/rev5-control-guidance/) ·
[DeployOpen 5.2.0 explainer](https://deployopen.com/certifications/nist-sp-800-53/guides/nist-800-53-release-5-2-0-changes).

**Found in window:** **OSCAL content 1.6.0 (2026-10-22)** upgraded the NIST artefacts to **OSCAL 1.2.3** — the exact version Portal's exporter declares (`portal/modules/compliance/core/oscal_export.py:12`), so **Portal is current**. SP 800-53 rev **5.2.0** did not change in the window (SA-15(13), SA-24, SI-2(7) were 2025-08-27 and are in no baseline). compliance-trestle **5.2.2** (2026-12-08) exists and is not used by Portal. No NERC CIP standard/filing date that would move `T3-COMPLIANCE-REG-001` was found.

**Verdict:** **keep**; nothing to adopt. The one residual question is whether Portal's OSCAL *output* validates against the 1.2.3 schema in the same release — that is a live-run check for the orchestrator, not a research item.

## Area 19 — Data

**Sources checked:** [DuckDB releases](https://github.com/duckdb/duckdb/releases) · [DuckDB PyPI index](https://simple-repository.app.cern.ch/project/duckdb).

**Found in window:** DuckDB **2.0.0 "Cyanoptera" (2026-10-21)** and **2.0.1 (2026-11-20)**; 2.1 is dev-only. Portal's lock is **2.0.1** (`uv.lock:1738-1739`), i.e. current. **Verdict:** **keep**.

## Area 20 — CAD

**Sources checked:** [build123d releases](https://github.com/gumyr/build123d/releases) ·
[OpenSCAD 2026.11-RC1 (2026-11-23)](https://lists.openscad.org/empathy/thread/MEJGNY2JMK6SUG4IMEJVMIUII2BHFBLC) ·
[OpenSCAD 2026.11-RC0 (2026-11-07)](https://github.com/openscad/openscad/releases/tag/openscad-2026.11-RC0).

**Found in window:** **build123d 0.14.0 (2026-12-04)** — adds **sheet-metal modelling** (`BuildSheet`, `flange`/`hem`/`bend`/`jog`/`miter`, `unfold` to a flat pattern), reworks projection, and makes several **breaking** changes (empty results are empty shapes rather than `None`; `Face.wire()` raises on holes; `Plane.rotated` semantics). 0.15 will swap the OCP binding for `nanocct`. Portal pins **0.13.0** (`uv.lock:397`) and its CAD emitters (`part_plan.py`, `b123d_emitter.py`, `mesh_validator.py`) read builder results — the `is None` → empty-shape change is exactly the kind of break that silently degrades a render. **OpenSCAD**: Portal's `Dockerfile.cad:7` uses `openscad/openscad:dev` (a rolling snapshot; the Dockerfile comment says "OpenSCAD 2026.11.16") while the first RC in six years is 2026.11-RC1 — the `:dev` tag is unpinned and now *ahead of* the RC line.

**Verdict:** **trial** build123d 0.14 in the CAD container (needs the empty-shape audit first), and **adopt** a pinned `openscad` tag once 2026.11 ships (record the unpinned `:dev` as a risk now).

## Area 21 — Pipeline / engines / Open WebUI / MCP

**Sources checked:** [oMLX releases](https://github.com/jundot/omlx/releases) · [releasealert oMLX history](https://releasealert.dev/github/jundot/omlx) ·
[Ollama releases](https://github.com/Ollama/ollama/releases) ·
[Open WebUI CHANGELOG](https://raw.githubusercontent.com/open-webui/open-webui/main/CHANGELOG.md) ·
[OWUI MCP-client scorecard (2026-12-09)](https://mcpclients.dev/clients/open-webui/) ·
[MCP release notes index](https://releases.sh/modelcontextprotocol) ·
[OWUI PR #33087 (MCP 2026-07-28)](https://github.com/open-webui/open-webui/pull/33087).

**Found in window:** oMLX **0.8.5 stable (2026-12-04)** is Portal's seat engine; **0.8.6rc1 (2026-12-07)** adds DFlash for Qwen4 (+44% two-request throughput on an M3 Ultra, vendor) and is explicitly "use 0.8.5 if you need stable" — **status unchanged from the 2026-12-10 note**. New and not in that note: 0.8.5 also ships an **experimental Transformers engine for models with no MLX port**. Ollama **0.40.21 (2026-12-04)** stable / **0.40.22-rc1 (2026-12-05)** — unchanged. **Open WebUI v0.14.0 (2026-12-07)** is Portal's pin and the newest release. **MCP**: Python SDK **2.3.0** (2026-10-02) is in both OWUI and Portal (`uv.lock:3544`); spec **2026-07-28** is current; the 2.x SDK carries three breaking behaviours (one request per server instance; same-origin-only HTTP redirects; invalid `x-mcp-header` fails at registration) — Portal's `MCPServer` servers are the surface to check.

**Verdict:** **keep** everything; **trial** the oMLX Transformers engine only if a PyTorch-only model is adopted (it would make e.g. an unported OCR/ASR model runnable), and **note** the MCP 2.x `one-request-per-instance` rule as a risk for Portal's own servers.

## Coverage table

| # | Area | Incumbent (file) | Sources checked | In-window items | Verdict |
| --- | --- | --- | --- | --- | --- |
| 1 | image | mflux 0.24.0, roster flux2/flux3/qwen-2.1/z-image (`mflux_mcp.py:105`) | mflux releases+README+PRs, BFL blog/models, HF BFL org, Minutes-of-AI, reapi/aiwiki Qwen, HF Hunyuan, EastFrontier | MFLUX 0.24.0 (Oct 27), FLUX 3.1 closed, Qwen-Image-2.1/2.1-Turbo open, Qwen-Image-3.0 closed, SeedVR2 upscale in mflux | 1 trial, 1 new capability, rest keep/ignore |
| 2 | video | ltx-2-mlx 0.18.0, LTX-2.5 q4 (`video_mlx_mcp.py:1-17`) | ltx-2-mlx releases/CHANGELOG/README, HF ltx-2.5-mlx, BFL models | 0.18.0 (Oct 22) latest tag; retake/extend/a2v unexposed; Wan 3.0 closed, Hunyuan 1.5 / MiniMax H3 licence-restricted | no model change; tool candidates |
| 3 | music | ACE-Step 1.5 XL-Turbo + 1.7B LM (`music_mcp.py:48-51`) | ACE-Step GitHub/HF, AlphaSignal, RaoMusic, nagiworld | no new ACE-Step; 4B LM path; licence ambiguity; YuE2 (Sep 9) symbolic-score alternative, CC BY-NC | 1 trial (LM 4B) |
| 4 | speech TTS | mlx-audio 0.6.10: Kokoro, Qwen3-TTS 1.7B, Higgs v2 clone (`mlx-speech.py:79-100`) | mlx-audio releases+README+DeepWiki | 0.6.4→0.6.10; Higgs v3, OmniVoice, ZONOS3, MOSS-TTS available | 1 trial (Higgs v3) |
| 5 | transcription | Parakeet-TDT-v3 + Sortformer (`mlx-transcribe.py:95,103`) | ASR leaderboard mirrors, HF TranscribePsy2, NeMo table, mlx-audio | TranscribePsy2 (Dec 10), Cohere Transcribe 2 in mlx-audio 0.6.10, Nemotron 3.5 Transcribe | 1 trial |
| 6 | OCR | Tesseract + PyMuPDF (`Dockerfile.mcp.ocr:6-12`) | mlx-vlm OCR READMEs ×3, PaddleOCR-VL-1.8 card, brasspage, OCR survey, RankShift, ParseBench-2 | PaddleOCR-VL-1.8 MLX (0.7–1.8 GB), GLM-OCR, DeepSeek-OCR 2, dots.mocr | trial (adopt path) |
| 7 | documents | Docling 2.156.0 (`uv.lock:1572`) | Docling releases, gpujournal/ai-opensource Granite Docling V2, ParseBench-2 | Docling 2.157.0; Granite Docling V2 2B (Nov 23) | trial (V2), keep Docling |
| 8 | RAG/embed/rerank | EG2 768d `:8946`, Qwen3-VL rerank `:8942`, LanceDB 0.42.1 | MTEB models+3 aggregators, ai-opensource | Nemotron-3.5-Embed/Rerank, opensearch-neural-embed, Qwen3-Embedding-8B #1 RTEB; EG2 below EG1 on text retrieval | ignore swap, risk note |
| 9 | memory | memory MCP `:8920`, LanceDB+DuckDB | Graphiti releases, SOTA/Memorinth/ainomam/agentskills/ainave | Graphiti 0.32.1 embedded Relate + MCP v1.1.5; mem0 2.2.1; Letta→letta-code | new module candidate |
| 10 | research/browser | SearXNG + obscura pin `14da23dd` | obscura comparison v0.2.7, Crawl4AI changelog, Firecrawl newsletter, SearXNG releases | Obscura 0.2.7; Crawl4AI 0.9.6 security; Firecrawl Local | trial pin bump; ignore the rest |
| 11 | coding/agents | opencode + `pi` LoRA profiles; Qwen3.8-27B seat | opencode CHANGELOG/releases, gravity.fast, ISD tracker | opencode 2.5.1; big coding models >64 GB | ignore (no file change) |
| 12 | security/detection | pySigma 1.5.1, yara-python 4.5.4 (`uv.lock`) | pySigma releases, YARA-X releases+history, Foundation-Sec blog/card/report, RE-wiki, cve.tools | pySigma 2.1.1/2.1.2 security fixes → 2.4.0; YARA-X 1.25.0; angr-mcp; no newer Foundation-Sec | 2 trials + 1 new capability |
| 13 | netforensics | host tooling via `netforensics_mcp` | Zeek releases+community, Suricata/Zeek comparison, cve.tools | Zeek 9.0.2/8.0.12 CRITICALs; Suricata 8.0.8; Snort 2 EOL | adopt (host patch) |
| 14 | binresearch | Kali-rolling + ropper (`Dockerfile.binresearch`) | Ghidra releases, RE-wiki, cve.tools | Ghidra 12.2, radare2 6.2.4/r2mcp, angr 10.0.5/angr-mcp | trial angr-mcp |
| 15 | vulnintel | 7 feeds (`vulnintel_mcp.py:53-61`) | SecSIG framework guide, feed URLs as declared | no feed change; CWE 5.0 | keep |
| 16 | MITRE/ATT&CK | static JSON, last commit 2026-07-22; D3FEND via pySigma | ATT&CK updates index, cti releases, Intelligence-View changelog, D3FEND changelog, SecSIG | ATT&CK v20.0 (Oct 13) + v19 split; D3FEND 1.6.0; CWE 5.0 | trial refresh + version stamp |
| 17 | ICS/OT | scapy 2.8.0 modbus | D3FEND changelog, NeMo table, Portal code | no new dissector; ATT&CK-ICS mappings in D3FEND 1.5/1.6 | keep |
| 18 | compliance | OSCAL 1.2.3 exporter (`oscal_export.py:12`) | oscal-content releases+catalog YAML, trestle releases, FedRAMP, DeployOpen | OSCAL content 1.6.0 → 1.2.3; trestle 5.2.2 | keep (already current) |
| 19 | data | DuckDB 2.0.1 (`uv.lock:1738`) | DuckDB releases, PyPI index | 2.0.0/2.0.1; 2.1 dev | keep |
| 20 | CAD | build123d 0.13.0, OpenSCAD `:dev` | build123d releases, OpenSCAD RC threads | build123d 0.14.0 (sheet metal, breaking); OpenSCAD 2026.11-RC1 | trial 0.14; pin OpenSCAD |
| 21 | pipeline/engines/OWUI/MCP | oMLX 0.8.5, Ollama 0.40.x, OWUI 0.14.0, MCP SDK 2.3.0 | oMLX releases+history, Ollama releases, OWUI changelog+scorecard+PR, MCP index | 0.8.6rc1 (rc), 0.40.22-rc1, OWUI 0.14.0 (current), MCP 2026-07-28 | keep; 2 risk notes |
| 22 | models (general/vision ≤64 GB) | Qwen4-35B-A3B, Qwen3.8-27B, Qwen3.6-35B-A3B, Gemma 4, Nemotron 3.5 Lightning, Granite 4.1, Inkling 2 Mini | shattered.io, aifoundationtools, ISD tracker, ModelDisect, krakowiak, AIMap, ai-opensource, Tiny League, GPUJournal, IBM Granite docs | Qwen4-35B-A3B (seated), Kimi K3.1/DeepSeek V4.1/GLM-5.3 too big, Molmo 3 (Dec 3), Nemotron 3.5 Bolt E4B, Granite Docling V2, no Phi-5 | keep seats; 1 trial (Bolt E4B) |
| 23 | council | multi-advisor route, `modules.council` (`config/portal.yaml:27`); no upstream library | Portal's own config; the seated models' release pages already swept in Area 22 | none specific to council | keep |
| 24 | media (module) | container for image/video/music/speech/transcribe tools | the five release sets in Areas 1–5 | none of its own | keep |
| 25 | general | router seat + general/deep workspaces (`config/backends.yaml:22-60`) | the model trackers in Area 22; OWUI changelog (Area 21) | none new for the router class | keep |
| 26 | orchestration | `orchestration_arm` policy (planner/review/calibration, `config/portal.yaml:74-105`) + git/pipeline MCPs | opencode releases + MCP release index (Area 11/21) | opencode 2.5.x (operator-side) | keep |
| 27 | security_redteam | offensive-generation variants, `modules.security_redteam` (`config/portal.yaml:64`) | abliterated/uncensored model trackers in Area 22; no library pin of its own | no new abliterated weight in the opened sources | keep |

## Areas with no in-window item (searched, nothing new)

**Council** (`config/portal.yaml:27`, multi-advisor route). Portal-internal; no upstream library
to track. Checked: the route's own config, and the seated models' release pages already swept in
Area 22. Nothing in the window changes a council seat or the voting policy. **Keep.**

**Media module** (`config/portal.yaml:46`). The module is the container for the tools in Areas
1–5 (mflux `:8933`, video-mlx `:8935`, music `:8912`, mlx-speech `:8918`, transcribe `:8924`);
its own "upstream" is those five, so its sweep *is* Areas 1–5. No separate item. **Keep.**

**General** — router seat `gemma-4-E4B-it-OBLITERATED` (`config/backends.yaml:81`) and the
general/deep workspaces. Checked the model trackers in Area 22 for a router-sized challenger:
none was opened with a published classification or tool-routing number. Open WebUI's own model
picker (Area 21) changed nothing about routing. **Keep** the E4B router.

**Orchestration** — `orchestration_arm` planner/review/calibration policy
(`config/portal.yaml:74-105`), plus the `git` `:8950` and `pipeline` `:8928` MCPs. The only
in-window movement is the agent harness (opencode 2.5.x, Area 11), which is an operator-side
install. No policy change is proposed. **Keep.**

**Security redteam** — offensive-generation variants (`config/portal.yaml:64`); no library of its
own, so the sweep is the abliterated/uncensored model surface. The opened trackers showed no new
abliterated weight in the window; the seated `Inkling-2-Mini-abliterated` and
`portal5/hauhaucs-qwen36-35b` remain the current arms. **Keep.**

## Step 4 — ranked shortlist (every found item, with its call)

Calls: **adopt** = take it now, low risk, clear win. **trial** = worth a bounded experiment, cost named. **ignore** = one of the four criteria (worse than incumbent on evidence / cannot run on a 64 GB arm64 Mac / cloud-only or no local weights / licence forbids personal local use) — named per row. "Inert" means no Portal file would change.

### Adopt

| Item | Why | URL | Portal file |
| --- | --- | --- | --- |
| Zeek 9.0.2 (host) | Two CRITICAL use-after-frees and a DCE-RPC evasion fix; security patch, no code change | [zeek v9.0.2](https://github.com/zeek/zeek/releases/tag/v9.0.2) | none (host install); operator action |
| Pin the OpenSCAD tag | `openscad/openscad:dev` is a rolling snapshot already ahead of 2026.11-RC1; unreproducible CAD renders | [OpenSCAD 2026.11-RC1](https://lists.openscad.org/empathy/thread/MEJGNY2JMK6SUG4IMEJVMIUII2BHFBLC) | `Dockerfile.cad:7` |

### Trial

| Item | Why | Cost | URL | Portal file |
| --- | --- | --- | --- | --- |
| pySigma 2.x (2.4.0) | 2.1.1/2.1.2 fixed a Jinja sandbox escape → RCE and a ReDoS in templates/matching; Portal feeds it agent-supplied YAML and sits on 1.5.1 | All `pysigma-backend-*` plugins must support 2.x; rule/pipeline behaviour checks; safest path is 2.1.2 first (security) then 2.4.0 | [pySigma releases](https://github.com/SigmaHQ/pySigma/releases) | `pyproject.toml:72-80`; `portal/modules/detection/tools/detection_mcp.py:57-96` |
| MITRE catalog refresh + version stamp | Enterprise JSON last touched 2026-07-22, so ATT&CK v19.2 (Aug 5) and v20 (Oct 13) techniques are absent; no way to prove freshness | ~1 script run + a `version` field; also refresh the ICS catalog in the same commit | [ATT&CK v20 in the tracker](https://mitre.heyshahrukh.me/guide/changelog) | `portal/modules/security/core/siem/mitre_attack_techniques.json`, `mitre_ics_techniques.json`, `scripts/refresh_mitre_ics_catalog.py:22-23` |
| PaddleOCR-VL-1.8 via mlx-vlm | 0.9B MLX parser: 0.70 GB at 4-bit, 1.9 GB peak, 1,942/1,955 words in 20 s vs Tesseract 1,878 in 35 s on the same 10 pages; Portal's OCR engine is Tesseract | Host job or models container with `mlx-vlm`; new admission key ~2 GB; page-image plumbing already exists in `ocr_pdf` | [card with M4 Pro measurements](https://huggingface.co/mlx-community/PaddleOCR-VL-1.8-bf16), [independent 6-model test](https://brasspage.com/mlx-ocr/) | `Dockerfile.mcp.ocr:6-12`; `portal/modules/ocr/tools/ocr_mcp.py:60-101` |
| build123d 0.14.0 | Sheet metal + flat-pattern (`unfold`) is a genuine new CAD capability; also a kernel change is coming in 0.15 | Breaking `None`→empty-shape semantics need an audit of `b123d_emitter.py` / `part_plan.py` before the bump | [build123d 0.14.0](https://github.com/gumyr/build123d/releases) | `pyproject.toml:106`; `Dockerfile.cad:56-58` |
| YARA-X behind the YARA tools | VirusTotal's Rust engine (v1.25.0, 2026-11-26) is the maintained line for the rule language Portal already compiles | Two tools change engine; rule-compat check on the committed rule corpus | [YARA-X releases](https://github.com/VirusTotal/yara-x/releases) | `portal/modules/detection/tools/detection_mcp.py:98-124` |
| TranscribePsy2 0.6B or Cohere Transcribe 2 as the ASR A/B | TranscribePsy2 claims 19%/17% fewer errors than Parakeet v3 on all 25 leaderboard sets at the same size; Cohere Transcribe 2 is already loadable in Portal's installed mlx-audio 0.6.10 | TranscribePsy2 has no MLX path (GGUF/NeMo) — that is the trial's cost; Cohere is the cheaper arm | [TranscribePsy2](https://huggingface.co/blog/qvac/transcribepsy2), [mlx-audio 0.6.10](https://github.com/Neywa-Labs/mlx-audio/releases/tag/v0.6.10) | `scripts/mlx-transcribe.py:95,103` |
| ACE-Step 5Hz LM 4B | The model card pairs the ≥24 GB tier with the 4B planner; Portal runs the 1.7B on a 64 GB host | One env var (`MUSIC_ACE_LM`) + a listen test; ~3 GB more resident | [ACE-Step README](https://github.com/ACE-Music/ACE-Step-1.5/) | `portal/modules/media/tools/music_mcp.py:51` |
| Higgs Audio v3 as clone engine | Same family as the seated v2, adds inline emotion/style tokens and 100 languages in mlx-audio | New loader path in the speech service; tool schema for control tokens | [mlx-audio README model table](https://github.com/Neywa-Labs/mlx-audio) | `scripts/mlx-speech.py:92-100` |
| Obscura pin bump | v0.2.7 (2026-11-13) is newer than a commit pin that carries no date; cheap and reversible | Must establish the pin's date first (`git describe` on the clone) | [obscura comparison, v0.2.7](https://www.jonlabs.ch/blog/comparatif-browser-agents-ia) | `deploy/browser-mcp/Dockerfile:15` |
| YuE2 3B (2026-09-09) | The only open song model with an editable symbolic score, zero-shot covers and agentic editing — a capability ACE-Step 1.5 does not have | New runtime (no MLX port found; 24 GB CUDA documented), CC BY-NC weights (personal use fine, commercial needs a licence); a trial must decide whether the score editing is worth a separate engine | [YuE2 repo](https://github.com/multimodal-art-projection/YuE), [paper](https://arxiv.org/abs/2609.33757) | `portal/modules/media/tools/music_worker.py` (new engine branch), `music_mcp.py:62` |
| Nemotron 3.5 Bolt E4B (8B/4B active, OpenMDW-1.1, 2026-10-23) | A same-family small MoE sitting below the seated Nemotron 3.5 Lightning 30B-A3B daily seat; GGUF/MLX listed | One seat-hint swap on a bench lane, then the daily seat A/B | [GPUJournal Nemotron listing](https://gpujournal.ai/models), [AIMap](https://aimap.page/en/models/compute/open-models/) | `config/backends.yaml:56` (daily seat), bench lanes |
| mflux 0.24 measured-admission re-read | 0.24's bf16 row-strip VAE decode cuts decode memory 7–14 GB → ~1.6 GB at 1024² on FLUX3/FLUX.2/Z-Image/Ideogram 4, and `--small-text-encoder` cuts qwen-2.1's download 17.5 GB → 2.1 GB; Portal's admission keys for `flux3-klein` (23.0, "not measured here") and `qwen-2.1` (26.0, "reasoned, not measured") predate that | One live peak-RAM re-read per roster key; no code change unless the numbers move | [mflux 0.24.0 notes](https://github.com/mflux-community/mflux/releases/tag/v.0.24.0) | `portal/modules/media/tools/_admission.py:44-56` |
| Granite Docling V2 2B | A 2B Apache-2.0 end-to-end document parser that would remove Docling's multi-model layout stack | Second extraction path; must be measured on the compliance corpus against the incumbent `HybridChunker` output | [Granite Docling V2 listing](https://ai-opensource.com/models/) | `portal/modules/research/tools/rag_mcp.py`; `portal/platform/retrieval/chunking.py` |

### Ignore (criterion named)

| Item | Criterion | Note |
| --- | --- | --- |
| FLUX 3.1 Image (2026-12-03) | cloud-only / no local weights | "no open weights"; licensed weights by sales ([OpenTools](https://opentools.ai/news/flux-3-1-image-pricing-api-guide)) |
| FLUX 3.1 Video | cloud-only | BFL API |
| Qwen-Image-3.0 / 3.0-Pro | cloud-only | no repo, no licence published ([reapi](https://reapi.ai/blog/is-qwen-image-3-open-source)) |
| Hy-Image-3.5-preview | cloud-only | closed weights ([EastFrontier](https://intelligence.eastfrontier.com/models/versions?universe=Image+Generation)) |
| Qwen4-Max | cloud-only | API only, fine-tune/self-deploy marked unsupported |
| Kimi K3.1 Pro (2.8T, 1,561 GB) | cannot run on 64 GB | custom licence too |
| DeepSeek V4.1 Flash 1017 (552B, 510 GB) | cannot run on 64 GB | MIT |
| GLM-5.3 (753B, 756 GB) | cannot run on 64 GB | custom licence |
| MiniMax M3.1 Flash (428B, ~257 GB @4-bit) | cannot run on 64 GB | conditional licence |
| Nemotron 3.5 Super VL / Bolt 74B | cannot run on 64 GB | 72 GB @4-bit / 37 GB — over the seat budget with KV |
| Gated: Qwen3-Embedding-8B swap | worse than incumbent on evidence for *this* deployment | text-retrieval numbers are better, but a reindex + fusion re-tune is not justified by the EG2 regression alone — needs a 1k-query slice first |
| mem0 / Letta | not a capability Portal lacks | mem0 needs a second service; Letta is a whole harness |
| Crawl4AI / Firecrawl Local | no gap; licence unverified for Local | Portal already has SearXNG + Obscura |
| Wan 2.5 / 3.0 | cloud-only | open line stops at Wan 2.2 ([cinemadrop](https://www.cinemadrop.com/blog/open-source-ai-video-generator)) |
| HunyuanVideo 1.5 / MiniMax H3 | no MLX path + licence restriction | Hunyuan Community excludes EU/UK/South Korea; H3 excludes US/EU/UK/South Korea — neither can be relied on here, and Wan 2.2 already covers the 5B slot |
| Snort 2 | EOL | rules stop 2026-10-21; not used by Portal |
| Docling 2.157.0 | inert | same bullets the 2026-12-10 sweep already judged inert |
| compliance-trestle 5.2.2 | inert | Portal's exporter is already OSCAL 1.2.3 |
| opencode 2.5.1 / opencode-native preview | inert in this repo | harness version is the operator's local install |
| DuckDB 2.1 | inert | dev-only; lock already 2.0.1 |

## New module candidates (ranked)

1. **Graphiti 0.32.1 — temporal knowledge-graph memory** ([releases](https://github.com/getzep/graphiti/releases), [MCP v1.1.5](https://agentskills.codes/blog/best-memory-mcp-servers-for-claude-code-2026)).
   *What:* entities and relationships as graph edges carrying `valid_at`/`invalid_at`, ingested from episodes with a bi-temporal `reference_time`; the 0.32.1 **Relate** driver runs embedded in the Python process, so no Neo4j/FalkorDB service is required.
   *Why it improves Portal:* `:8920` stores flat memories; "which vendor were we using in Q1" is unanswerable today, which is exactly the hunt/compliance question shape.
   *Integration shape:* MCP server (the reference `mcp_server` already ships `add_memory`, `search_memory_facts`, `search_nodes`, `summarize_saga`), host-native like the other `launchd` servers. Needs a local extractor model — the seated `granite4.1:8b` or `general-fast` is the natural one.
   *Licence:* Apache-2.0. *Fit:* arm64/local — pure Python + embedded store. *Trial:* ingest one week of casefiles and ask three time-scoped questions.
2. **SeedVR2 upscaling through the existing MFLUX MCP** ([mflux README model table](https://github.com/mflux-community/mflux/blob/main/README.md)).
   *What:* 3B/7B diffusion upscaler, described by mflux as "best upscaling model", already installable in the mflux Portal wraps.
   *Why:* Portal's image pipeline ends at generation; there is no upscale/restore tool. Generated 1024² images are the obvious input.
   *Integration:* one roster key + `mflux-generate-seedvr2` binary mapping + an admission entry, exposed as `upscale_image` on `:8933`. *Licence:* not stated in the mflux table — ByteDance's SeedVR2 card must be read first (mflux flags DreamLite as non-commercial and does not flag SeedVR2). *Fit:* 3B at 8-bit is comfortably inside 64 GB. *Trial:* upscale one 512px render ×4 and compare against a 1024px regen.
3. **`angr-mcp` — symbolic execution behind MCP** ([RE-wiki](https://initialrise.github.io/REWiki/05-tools/tool-catalog/)).
   *What:* angr 10.0.5 ships `pip install "angr[llm]"` → `angr-mcp`; CFG recovery, constraint solving, "the only symbolic engine with a first-party agent interface".
   *Why:* binresearch today is ropper + Kali CLI tools; nothing answers "what input reaches this branch".
   *Integration:* MCP server in the binresearch container (stdio → `stdio_bridge_mcp.py:8949` shape). *Licence:* BSD-style. *Fit:* pure Python, CPU. *Trial:* one CTF-style binary, one reachability question.
4. **MCP Apps UI resources for Portal's MCP servers** ([MCP release notes](https://releases.sh/modelcontextprotocol), [OWUI scorecard](https://mcpclients.dev/clients/open-webui/)).
   *What:* the first official MCP extension (2026-07-28): a server returns `ui://` resources the client renders; OWUI v0.14.0 supports it.
   *Why:* Portal's tool results are text/JSON; media jobs (`music_start`, `video_start`), diff previews and casefile tables would render natively.
   *Integration:* pipeline feature + per-server resources on the existing MCP servers (no new service). *Licence:* spec + SDK MIT. *Trial:* render one `music_status` result as a player card.
5. **A `parse` service from the 0.6B–2B 2026 parser class** (PaddleOCR-VL-1.8, Nemotron 3.5 Parse 631M, Granite Docling V2 2B).
   *Why a module and not just an OCR upgrade:* Portal currently has an OCR module (off) and Docling inside RAG. A single "document parse" MCP with Markdown/JSON output and table/formula prompts would serve OCR, RAG ingest and compliance extraction from one measured model. *Integration:* MCP server; *Fit:* MLX (Paddle) or oMLX Transformers engine for the non-MLX ones. *Trial:* 20 pages of the compliance corpus through each of the three and the incumbent Docling.

(Rejected as new modules: Firecrawl Local — no gap and licence unread; mem0/Letta — covered above.)

## Step 5 — what the 2026-12-10 sweep missed, and why

The 2026-12-10 note's window was 2026-12-06 → 2026-12-10 and it read the engine/model release pages well. What it did not do is check the **library and service** release lines at all. Items inside its own five-day window that it should have carried:

| Missed item | Date | Source it did not check |
| --- | --- | --- |
| **Ideogram 4.6 Dev** (and 4.0) | in window | the Ideogram release page (operator already identified this; separate lane) |
| **mlx-audio 0.6.10** — adds Cohere Transcribe 2 / Nano | 2026-12-07 | [mlx-audio releases](https://github.com/Neywa-Labs/mlx-audio/releases) |
| **TranscribePsy2** 0.6B, beats Parakeet v3 on all 25 leaderboard sets | 2026-12-10 | [HF blog](https://huggingface.co/blog/qvac/transcribepsy2) / Open ASR board |
| **pySigma 2.4.0** (and the 2.1.1/2.1.2 RCE+ReDoS fixes) | 2026-12-05 / 11-22 | [pySigma releases](https://github.com/SigmaHQ/pySigma/releases) |
| **compliance-trestle 5.2.2** | 2026-12-08 | [trestle releases](https://github.com/oscal-compass/compliance-trestle/releases/tag/v5.2.2) (inert, but it should have been listed) |
| **Zeek 9.0.2 / 8.0.12** CRITICALs | 2026-12-02 | [zeek releases](https://github.com/zeek/zeek/releases/tag/v9.0.2) |
| **build123d 0.14.0** | 2026-12-04 | [build123d releases](https://github.com/gumyr/build123d/releases) |
| **opencode 2.5.0/2.5.1** | 2026-12-09 | [opencode CHANGELOG](https://github.com/anomalyco/opencode/blob/dev/CHANGELOG.md) |

Root cause, in one line: **the sweep treated "engine and model" as the whole landscape.** Its "Image, video, music, speech" close-out sentence asserted nothing in the window would change `:8912/:8918/:8924` without opening the library that backs two of those three. Fix for the daily brief generator: add a fixed "library release watch" leg — `uv.lock` top-40 packages × their GitHub releases — and a "static data catalog" leg (MITRE/CWE/OSCAL/ATT&CK versions with their release pages), both independent of the five-day window.

Second, smaller failure of method: the sweep's own scope ("not just 5 days" is this pass's job) meant a six-week-old engine release (**MFLUX 0.24.0, 2026-10-27**) that changed the image roster and the VAE memory profile was invisible to it, and so was **ACE-Step's 4B planner** (April). A 90-day pass catches those; a five-day pass structurally cannot, so the daily brief should carry a rolling "last release older than the window that the seated component never took" list.

## What this pass keeps

- Seats stay: `Qwen4-35B-A3B`, `Qwen3.8-27B`, `Qwen3.6-35B-A3B`, Gemma 4, Nemotron 3.5 Lightning, Granite 4.1, Foundation-Sec-8B-Reasoning, Inkling 2 Mini. No in-window model that fits 64 GB beat any of them on an opened board; the in-window flagships that are better do not fit.
- The weekly stable-only engine updater keeps its policy: 0.8.6rc1 and 0.40.22-rc1 are both release candidates and both are outside it by design (`scripts/engine_autoupdate.py`, `scripts/check_updates.py`).
- Open WebUI stays at 0.14.0 — already the newest.
- OSCAL export stays at 1.2.3 — already what NIST publishes.

## Sources not used as proof, and what was not fetched

- **Artificial Analysis image arena** was not fetched: the brief lists it, and it is a
  JS-rendered board; every image ranking in this note comes from a model card, a release note or
  an independent page, never from AA. No AA image Elo is quoted.
- **Hugging Face "trending" and new-model pages** were not opened directly; new-model discovery
  came from the trackers in the source lists (ISD, Minutes of AI, ai-opensource, ModelDisect,
  EastFrontier) and each listed item was then tied to a primary card or release page where one
  existed. Items I could only reach through a tracker are called "listed" rather than "confirmed".
- **SearXNG** publishes no GitHub releases (its releases page is empty), so "no in-window
  release" is the only true statement about it; the compose image is `:latest`.
- **Ideogram 4.0 / 4.6 Dev** are named once in the image source list and are not researched here
  (separate lane, per the brief).
- Vendor numbers are the vendor's: oMLX DFlash +44%, MFLUX row-strip decode "1.6 GB instead of
  7–14 GB", ACE-Step "under 2 s on an A100", TranscribePsy2 "19% fewer errors". None was measured
  on this host. The two independent measurements quoted are the PaddleOCR-VL-1.8 MLX card
  (M4 Pro 64 GB) and brasspage's 6-model, 10-page run.
- **The obscura pin date** (`14da23dd`) is not recoverable from this tree; it needs a
  `git describe`/`git log -1` against the upstream repo.
