# Landscape second pass — coverage-audited sweep, 2026-12-10

Window: **2026-09-11 → 2026-12-10 (90 days)**, independent run (v2). The first sweep
(`docs/research/LANDSCAPE_20261210.md`, window 2026-12-06 → 2026-12-10) was model/engine
heavy; this pass is **coverage-first**: every module area gets its incumbent inventory, its
source list checked, and a coverage-table row even when nothing new was found. Ideogram is
handled by a separate lane and is listed here without re-research. Nothing here was run on
the Portal stack and no weights were downloaded.

Verdict lens (operator addendum): "ignore" only for — worse than incumbent on evidence,
cannot run on a 64 GB arm64 Mac at all, cloud-only/no local weights, or licence forbids
personal local use. Needing a different engine/runtime/library is **trial cost**, not a
reason to ignore.

## Top trials for operator review (max ~10)

Across upgrades and new modules; each names cost and what the trial would prove. Seated models move
only through the live instrument (MODEL_SEAT_PROCESS).

1. **Ming-Image-0.2-Design screen vs `flux3-klein`** (image) — #1 open-weights (AA Elo 1094±12), MIT, 6B. Cost: no MFLUX/MLX support yet — a PyTorch/ComfyUI path beside MFLUX or waiting for a port. Proves: whether the image default should move off FLUX 3 Klein (Elo 1038).
2. **Qwen3-Embedding-0.6B/4B A/B vs seated EmbeddingGemma 2** (RAG) — RTEB #1, Apache 2.0; plus the ops check that `:8946` runs bf16 (EG2 returns NaN/degraded embeddings in float16). Cost: index rebuild (dims) + live retrieval A/B. Proves: whether the single-embedder seat should move, and whether dtype is silently degrading recall today.
3. **Nemotron 3.5 Transcribe 30B-A4B** (ASR/diarization) — best open English WER + 8-speaker attribution + translation in one checkpoint. Cost: 34B→q4 ≈20 GB, CUDA-first (no MLX port found). Proves: whether :8924 should replace ASR+Sortformer-diarization with one model.
4. **Higgs Audio v3 vs seated v2 cloning voice** (TTS) — 4B, 100 languages, inline control tokens, already in mlx-audio. Cost: model id + live voice A/B on :8918. Proves: the cloning upgrade path now that Chatterbox is retired.
5. **YuE2 screen vs ACE-Step 1.5 XL-Turbo** (music) — the window's only quality challenger (3B, CC-BY-NC, best-of-N). Cost: new runtime (ComfyUI/audio.cpp). Proves: whether the music seat's ranking holds.
6. **Local Deep Research v2.0 as the deep-research engine behind portal-research** — MIT, MCP server, SearXNG-native (reuses :8088). Cost: install + prompt-injection review. Proves: citation quality of the incumbent single-loop vs a plan/search/reflect harness.
7. **MiroThinker-2.0 research-agent model** (Qwen3.6-35B-A3B fine-tune, Apache 2.0, UD-IQ4_XS ≈18 GB) — cost: seat + evaluation through Portal's own SearXNG loop (vendor numbers used cloud helpers). Proves: whether a research-specialized seat beats the general seat on real briefs.
8. **PaddleOCR-VL-1.8 as second OCR engine** (0.9B, Apache 2.0, OmniDocBench 97.44, deformed-page rectification) — cost: runtime path beside Tesseract in `portal/modules/ocr/tools/ocr_mcp.py`. Proves: scan/photo ingestion quality vs the :8940 incumbent.
9. **AutoTrust decision models (9b/35b/27b-vl) for router + council verdicts** — a new model class returning choices/probabilities/ratings, Apple-silicon ready. Cost: seat + calibration A/B against the LLM freehand. Proves: whether calibrated decision heads beat prompted verdicts for Layer-1 routing and council scoring.
10. **LTX-2.5 6-bit pack vs the `ltx-2.5-q4` default** (video) — new mlx-community builds (11-22). Cost: pack download + quality/memory screen within the existing CLI. Proves: whether the video seat's default tier can step up in quality within the 64 GB budget.

Adopt-tier (no trial needed, verify live): DuckDB 2.0.1 LTS (1.4 EOL 11-17 + traversal/CVE fixes), MFLUX 0.24.0 host (Pillow-13 CVE + `--small-text-encoder`/VAE-strip memory wins), ATT&CK v20.1 ICS catalog refresh via `scripts/refresh_mitre_ics_catalog.py`, ltx-2-mlx ≥0.18.0 host, RE tools current (Ghidra 12.1.4/radare2 6.2.4/angr 10.0.3), pySigma 2.x conversion probe before any floor move, mlx-vlm floor review (0.6.17 → 0.8.0 line), OSCAL content 1.6.0 corpus refresh.

## Incumbent inventory (Step 1)

| Area | Incumbent today | file:line |
| --- | --- | --- |
| Image | MFLUX host CLIs ≥0.24.0; roster flux2-klein / flux3-klein / qwen-2.1 / z-image | `portal/modules/media/tools/mflux_mcp.py:6-16`; `_admission.py:45` |
| Video | `ltx-2-mlx` CLI, default pack `ltx-2.5-q4`, Wan2.2-TI2V-5B fallback | `portal/modules/media/tools/video_mlx_mcp.py:61-86` |
| Music | ACE-Step 1.5 `xl-turbo` + `acestep-5Hz-lm-1.7B`, MiniMax fallback | `scripts/proofs/media_screen_catalog.yaml:11,214-215` |
| Speech TTS | mlx-audio host server :8918; Higgs v2 cloning, Kokoro narration | `pyproject.toml:60,157`; `config/portal.yaml` host_jobs |
| Transcription | mlx-audio STT + Sortformer diarization; faster-whisper fallback; :8924 | `pyproject.toml:153-165` |
| OCR/documents | Docling ≥2.156.0 (rag/chunking); Tesseract+PyMuPDF OCR MCP :8940 | `pyproject.toml:130`; `portal/modules/ocr/tools/ocr_mcp.py:24-27` |
| RAG/embedding/rerank | LanceDB ≥0.37.1; EmbeddingGemma 2 :8946; Qwen3-VL reranker :8942 | `pyproject.toml:136`; `portal/platform/retrieval/embedding.py:5`; `scripts/vl-retrieval-server.py` |
| Memory | Portal temporal knowledge graph on LanceDB | `portal/platform/memory/memory_mcp.py:1-19` |
| Research/browser | SearXNG :8088; research/browser MCPs | `portal/modules/research/tools/web_search_mcp.py`, `browser_mcp.py` |
| Coding/agents | opencode harness; `auto-coding` on Qwen3.8-27B `:opencode` | `config/backends.yaml:880-888` |
| Security cluster | pySigma ≥0.11 + backends; yara-python ≥4.5; Splunk; review :8943; rizin/radare | `pyproject.toml:72-80`; `portal/modules/detection/tools/detection_mcp.py:50-52` |
| Vulnintel/MITRE/ICS | NVD/EPSS/KEV/OSV feeds; embedded ATT&CK ICS STIX catalog | `portal/modules/vulnintel/tools/vulnintel_mcp.py`; `portal/modules/security/tools/mitre_mcp.py:247-258` |
| Compliance | OSCAL 1.2.3 export; 800-53 corpus; eval store :8948 | `portal/modules/compliance/core/oscal_export.py:12` |
| Data/CAD | duckdb; CadQuery + build123d | `portal/modules/data/tools/`; `portal/modules/cad/tools/` |
| Pipeline/engines | oMLX :8085 + Ollama :11434, stable-only weekly updater; mlx-lm ≥0.31.3 / mlx ≥0.32.2 / mlx-vlm ≥0.6.17; OWUI v0.14.0 | `scripts/engine_autoupdate.py:1-39`; `pyproject.toml:144-151`; `deploy/portal-5/Dockerfile.openwebui:7` |
| Models | seated roster (Qwen3.8-27B, Qwen3.6-35B-A3B, LFM2.5, Nemotron-3.5-Lightning, gemma4-26b, granite4.1, inkling-2-mini, Qwen4-35B-A3B) | `config/backends.yaml:32-217` |

## Coverage table (Step 3)

| # | Area | Sources checked (all fetched 2026-12-10 unless noted) | Items found in window | Verdict summary |
| --- | --- | --- | --- | --- |
| 1 | Image | MFLUX releases; BFL notes/blog; AA open+overall boards; gen-ai.news timeline; gpuwerk; VDF; EastFrontier; NVlabs/Sana; HiDream repo; nemotron-image-mlx PyPI; andrew.ooo | Ming-Image-0.2, H3-Image, FLUX 3 Klein Base, Fibo 2.0, MOSS-Image, Nemotron-Image-30B, Qwen-2.1-Turbo, MFLUX 0.20-0.24, closed frontier batch | trial: Ming-0.2 (+H3 low); adopt MFLUX 0.24 host; rest ignore/inert |
| 2 | Video | ltx-2-mlx releases; mlx-community pack card; mlxradar; NVlabs/Sana; TNW+DigitalTrends; outputweekly; VDF; aiwiki; jutsustudio; rapidmlx; BFL notes; ltx-video-mac | LTX-2.5 6-bit/MXFP4 packs, ltx-2-mlx 0.17/0.18, SANA-Video 2.0p/2.5, SoL-Refiner, HappyWan, FLUX 3.1 Video, H3 | trial: 6-bit pack, SANA-Video; ignore closed/cloud |
| 3 | Music | ACE-Step GitHub/HF; Moonbox news; creativeainews audit; raomusic; Stability notes; DiffRhythm2; songcreator | YuE2, ACE-Step licence clarification, Moonbox MLX packs, Magenta RealTime 2 | trial: YuE2 (+Magenta low); incumbent keeps |
| 4 | Speech TTS | mlx-audio releases+README; doesitrun; AssemblyAI; aiwiki; gpuwerk; ondalabs; quantacloud | mlx-audio 0.6.4-0.6.10, Higgs v3, Chatterbox retirement, MOSS-TTS v1.5, Ming-3.0-tts, F5-TTS 1.2.0, Qwen3-TTS tooling | trial: Higgs v3 A/B; adopt runtime updates; record Chatterbox EOL |
| 5 | Transcription | mlx-audio releases; swaroop.se; gpuwerk ASR; digitalapplied; fermionresearch; dograh; northflank | Nemotron 3.5 Transcribe, Qwen3-ASR rows, Phonon-2.5, Fluid Mini, Distil-v3.5, Voxtral 3, Cohere Transcribe 2 | trial: Nemotron-Transcribe (+Qwen3-ASR low) |
| 6 | OCR/documents | PaddleOCR-VL-1.8 card; deploygpu; gpuwerk OCR; koncile; paddleocr.dev; quidproquo; tinyanalysis; Docling via first sweep | PaddleOCR-VL-1.8, MiniCPM-OCR 1.0, OXR-1.0, LightOnOCR-3, Unlimited OCR 2, Surya 2.5, Docling/MinerU/marker releases | trial: PaddleOCR-VL-1.8 (+class at low); Docling keeps |
| 7 | RAG/embedding/rerank | maximem (MTEB/RTEB 11-23); gpuwerk MTEB; reranker.uk; Google EG2 tech report; iotdigitaltwinplm; theaiengineering | EG2 launch+tech report (incumbent), Qwen3-Embedding RTEB #1, harrier-oss, Nemotron-3.5-Embed, opensearch-neural, UltraBERT | needs-A/B: Qwen3-Embedding; ops check: EG2 float16 |
| 8 | Memory | Graphiti releases; cognee releases; ai-memory comparison; LanceDB case study; xerj; dexio; adityaarsharma | Graphiti embedded driver + 1.0rc1, Cognee local stack, Mem0 releases, Letta retirement | trial (low): Cognee/Graphiti screen; incumbent keeps |
| 9 | Research/browser | VDF LDR guide; LDR release; k3llar; apidog; crawl4ai; searxncrawl; firecrawl PR; tokenstrom; shandu PyPI | LDR 2.0.x, GPT Researcher 3.8.0, MiroThinker-2.0, Shandu 4.0.0, Firecrawl Local, crawl4ai 0.9.6, searxNcrawl, DeerFlow 2.2.0 | trial: LDR behind :8922; MiroThinker seat trial |
| 10 | Coding/agents | TerminalBlog archive; AgentVera; RepoJournal; Code×Radar; AGXmart; beevr | OpenCode v2 line (protocol break), Codex 0.167-0.172, Goose 1.58-1.61.1, Cline 4.1.27-28, OpenHands 1.35-1.47 | verify: host opencode version vs `:opencode` profile; rest inert |
| 11 | Security cluster | pySigma/YARA-X/Malcolm releases; RE-tools table; SRE-Bench; Sec-ACE blog; CTI-REALM arXiv; Prompt20 | pySigma ×5, YARA-X ×2, Ghidra/radare2/angr, Malcolm 26.12.0, SRE-Bench, Sec-ACE (tracked), CTI-REALM study | adopt: dep/tool currency; trial-instrument: SRE-Bench |
| 12 | Vulnintel/MITRE/ICS-OT | ATT&CK updates+changelog; SecSIG guide; 0dayNews KEV; SEPSES; cve.bz | ATT&CK v20/v20.1 (AI techniques, ICS content), CWE 5.0 (breaking), KEV steady-state | adopt: ATT&CK v20.1 refresh; trial: CWE 5.0 compat |
| 13 | Compliance | oscal-content releases; NIST catalog yaml; trestle; NERC weekly updates; OLIR mapping | OSCAL Content 1.6.0 (in OSCAL 1.2.3), NERC CIP-010-6/CIP-013-4 drafts + 2028-29 dates, trestle 5.2.2 | adopt: corpus refresh; record: NERC register dates |
| 14 | Data/CAD | DuckDB announcements/releases; text-to-cad releases; dudarik | DuckDB 2.0.0/2.0.1 LTS (1.4 EOL), text-to-cad v0.10-0.11 | adopt: DuckDB 2.0.1; trial-low: text-to-cad skills |
| 15 | Pipeline/engines/OWUI/MCP | ollamaherd; Ollama releases; unifiedmem; llmcheck; llm-releases; MCP cadence (first sweep) | oMLX 0.7→0.8.0, Ollama 0.40.0 MLX-default + 0.40.12-20, mlx-vlm 0.8.0, MCP cadence 2027-03 | keep engines; trial: mlx-vlm floor review |
| 16 | Models | aiadoption; gpuwerk autumn audit; PacketNebula; computingforgeeks; GPUJournal; HF Qwen4 post; llm-releases; Ollama notes | Bolt E4B/Super VL, Granite LLMON+Switch, AutoTrust, Molmo 3, MiMo V2.6, Nanbeige4.3, LFM3, Qwen4-35B-A3B, GLM-5.4, Qwen4-Max, oversize batch | trial: Bolt E4B (router), LLMON (injection), AutoTrust, Molmo 3; ignore oversize/closed |

## Per-area findings (Step 2)

### Area 1 — Image (incumbent: MFLUX host CLIs)

Incumbent (file:line): headless wrapper over per-family `mflux-generate-*` CLIs, `mflux >=0.24.0`
(`portal/modules/media/tools/mflux_mcp.py:6-7`); roster `flux2-klein`, `flux3-klein`,
`qwen-2.1`, `z-image` (`portal/modules/media/tools/mflux_mcp.py:9-16`); admission weight
`mflux:flux3-klein` 23.0 GB (`portal/modules/media/tools/_admission.py:45`).

Sources checked: [MFLUX releases](https://github.com/mflux-community/mflux/releases) (0.19.2→0.24.0, five releases in window), [BFL release notes](https://docs.bfl.ml/release-notes) + [FLUX 3.1 blog](https://bfl.ai/blog/flux-3-1), [Artificial Analysis AA-Image-T2I v2.1 open-weights board](https://artificialanalysis.ai/image/leaderboard/text-to-image/open-weights) (read 2026-12-10), [AA overall board](https://artificialanalysis.ai/image/leaderboard/text-to-image), [gen-ai.news image timeline](https://gen-ai.news/image-timeline), [gpuwerk local-image roundup 2026-12-07](https://gpuwerk.com/blog/local-image-generation-models/), [VDF licence/VRAM table 2026-10-14](https://vdf.ai/blog/best-local-image-generation-models/), EastFrontier model-version index, [NVlabs/Sana](https://github.com/NVlabs/Sana), [HiDream-O1-Image repo](https://github.com/HiDream-ai/HiDream-O1-Image), [nemotron-image-mlx PyPI](https://pypi.org/project/nemotron-image-mlx/), [andrew.ooo roundup](https://andrew.ooo/answers/best-open-weight-image-generation-models-2026-ranked/) (updated 2026-12-04). **Ideogram 4.0 / 4.5 / 4.6 Dev are the separate lane's scope — listed, not researched** (arena rows only: 4.0 Quality Elo 1023, 4.6 at 982 per [orcarouter](https://www.orcarouter.ai/blog/ideogram-4-6-dev-open-weights-tenstorrent)).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **Ming-Image-0.2-Design** (Ant Group inclusionAI) | 2026-11-25 | 6B DiT, **MIT**, **Elo 1094 = #1 open-weights** on AA open board (1094±12, 5,295 samples), 171 Elo behind best closed model | **trial** — top open image model, permissive licence. Cost: no MFLUX/MLX support yet (not in the [0.24.0 new-model list](https://github.com/mflux-community/mflux/releases/tag/v.0.24.0)); a trial means a PyTorch/ComfyUI path beside MFLUX or waiting for an MFLUX port. File: `portal/modules/media/tools/mflux_mcp.py` roster or a sibling tool; no published consumer-GPU timing yet (gpuwerk) |
| **MFLUX 0.20.0→0.24.0** (incumbent tooling, all in window) | 09-21→10-27 | 0.24.0 requires **Pillow ≥13** (fixes critical FlashPix JPEG heap overflow [GHSA-5x8w-8jj5-q52h]); `--small-text-encoder` for `qwen-2.1` (Qwen3.5-0.8B, **2.1 GB vs 17.5 GB** download) and flux2-klein; bf16 row-strip VAE decode for FLUX 3 / FLUX.2 klein / Z-Image / Ideogram 4 (**~1.6 GB vs 7–14 GB** decode); Krea 2 + depth ControlNet; FIBO 2, Anima, MOSS-Image-SFT, Iris-3B commands | **adopt** (host layer) — the wrapper docstring already requires ≥0.24.0; the memory wins land on this 64 GB host. File: host `mflux` install (no repo edit); optionally wire `--small-text-encoder` into the `qwen-2.1` roster entry (`portal/modules/media/tools/mflux_mcp.py`) |
| **H3-Image** (MiniMax, open weights) | 2026-11-10 | 33.1B DiT + H3 text encoder, **Elo 1066 = #2 open-weights**; MiniMax-H3-Image Community License — commercial self-hosting barred in EU/UK/KR/US without separate license | **trial (low)** — quality is proven (arena), but 33B needs quantization and a new runtime beside MFLUX; the US territorial condition needs a licence read before any personal deployment. Cost: quantized weights + new serving path |
| **FLUX 3 Image Klein Base** (open weights) | 2026-10-15 | 5.6B, 50-step CFG 3.5 base beside the rostered 16-step distilled; LoRA-training base, Kommunity License; MFLUX 0.23.0 runs it (`--model flux3-klein-base`) | **inert** — same family as the rostered `flux3-klein`; Portal does no image LoRA training |
| **Fibo 2.0** (Bria) | ~2026-10-18 | Elo 1035 (tied 3-5 open), **CC BY-NC 4.0 gated** (gpuwerk); MFLUX-native (`mflux-generate-fibo2`, JSON-caption prompts, edit turbo) | **trial (low)** — mflux-native so screening cost is a command; NC licence fits personal use |
| **MOSS-Image-SFT** (OpenMOSS) | 2026-10-11 (weights; mflux #914) | Runs fully in MLX incl. its Qwen3.5-9B text encoder | **trial (low)** — same; no independent arena row yet (checked AA board — absent) |
| **Nemotron-Labs-Image-30B-A3B** (NVIDIA) | 2026-11-25 | 30B/3B-active AR Mamba2/MoE image gen; NVIDIA non-commercial research licence; headline GenEval is framework-level (4×H100 harness), not the weights; **community MLX 8-bit port exists** (`nemotron-image-mlx` 0.1.0 PyPI 2026-11-26) | **trial (low)** — new architecture on MLX; expect harness-free quality well below the headline (dev.to analysis). Cost: separate mlx package beside MFLUX |
| **Qwen-Image-2.1-Turbo / Pro** | 2026-10-09 | 8-step distilled; **licence moved to Qwen Research License (non-commercial)** vs earlier Apache 2.0 (VDF, gpuwerk) | **keep, note licence** — rostered as `qwen-2.1`; fine for personal local use; flag if Portal use ever stops being personal |
| **Sana-Sprint 0.6B** in Apple Core AI catalogue | 2026-11-21 | 0.6B one-step-family T2I (0.1 s/1024px class on H100), Apache 2.0, MLX mirrors exist ([SceneWorks/Sana_1600M_1024px_mlx](https://huggingface.co/SceneWorks/Sana_1600M_1024px_mlx), re-licenced Apache-2.0 2026-07-31) | **ignore (worse on evidence)** — no arena row for Sprint; Sana's published quality tier sits far below the incumbent's 1038 (original Sana absent from top-30 open board). Speed is its only edge and MFLUX 4-step klein already covers fast |
| **FLUX 3.1 Image** | 2026-12-03 | API-only, no open weights (Elo 1186/1183, above Klein's 1038) | **ignore — cloud-only/no local weights** |
| **Nano Banana 3** (2026-12-08), **GPT Image 2.6** (Nov), **Kling Image 4.0** (11-17), **Seedream 5.5** (11-09, closed), **MAI-Image-2.7** (Nov), **Hy-Image-3.5-preview** (Tencent 09-22, closed) | window | all closed weights (AA boards, EastFrontier index, gen-ai.news timeline) | **ignore — cloud-only/no local weights** |
| **HiDream-O1-Image** (8B, MIT) | 2026-05-08 — outside window; nothing new inside it | Arena open-board Elo 979 vs incumbent Klein 1038; CUDA-first repo | **ignore — worse than incumbent on evidence** |
| **ERNIE-Image** (Apr, Apache 2.0), **GLM-Image** (Jan, MIT), **LongCat-Image** (Dec 2025), **HunyuanImage 3.0** (2025, 80B multi-GPU) | outside window | arena Elo 913/884/861/934 | **ignore — worse than incumbent on evidence** (and 80B MoE exceeds the 64 GB budget) |
| mlx-gen 0.41.0 (lpalbou, 2026-12-02) | window | alternative MLX runtime; FLUX.3 Klein distill+base, editing, LoRA | **inert** — same models MFLUX already serves; no capability delta |
| **Krea 2** + depth ControlNet (MFLUX 0.22.0/0.23.0 support, in window; model Jun 2026) | 10-08/10-16 | 12B, Krea Community License ($1M revenue cap) | **trial (low)** — mflux-native screen vs `flux3-klein`; absent from AA open top-30, so expect it below incumbent |

Coverage row (Image): incumbent MFLUX 0.24.0 host CLIs (`portal/modules/media/tools/mflux_mcp.py`) · sources: MFLUX releases, BFL notes/blog, AA open+overall boards, gen-ai.news timeline, gpuwerk, VDF, EastFrontier, NVlabs/Sana, HiDream repo, nemotron-image-mlx PyPI · items in window: Ming-0.2, H3-Image, FLUX 3 Klein Base, Fibo 2.0, MOSS-Image, Nemotron-Image-30B, Qwen-2.1-Turbo, MFLUX 0.20-0.24, closed frontier batch · verdicts above.

### Area 2 — Video (incumbent: ltx-2-mlx CLI)

Incumbent (file:line): headless wrapper over the `ltx-2-mlx` CLI, `VIDEO_MLX_BIN` default
`ltx-2-mlx`, default pack `ltx-2.5-q4`, opt-in Wan2.2-TI2V-5B fallback
(`portal/modules/media/tools/video_mlx_mcp.py:3-4,61-86`).

Sources checked: [dgrauet/ltx-2-mlx releases](https://github.com/dgrauet/ltx-2-mlx/releases) (0.17.0 10-20, 0.18.0 10-22), [mlx-community/ltx-2.5-mlx card](https://huggingface.co/mlx-community/ltx-2.5-mlx), [mlxradar news](https://mlxradar.com/news) (2026-11-22 builds), [NVlabs/Sana news](https://github.com/NVlabs/Sana), [TNW HappyWan](https://thenextweb.com/news/alibaba-happywan-wan-4-45-second-ai-video-fal) + [Digital Trends](https://www.digitaltrends.com/computing/alibabas-new-ai-video-model-fixes-choppy-scene-transitions-with-45-second-single-take-clips/), [outputweekly open-video roundup 11-02](https://outputweekly.com/news/best-open-weight-video-models), [VDF local-video table 11-04](https://vdf.ai/blog/best-local-video-generation-models/), [aiwiki 11-19](https://aiwiki.ai/wiki/best_open_weight_video_models), [jutsustudio Mac-video guide 11-01](https://jutsustudio.com/blog/local-ai-video-generator-mac/), [rapidmlx video docs](https://rapidmlx.com/docs/models/families/video), [BFL release notes](https://docs.bfl.ml/release-notes), [james-see/ltx-video-mac releases](https://github.com/james-see/ltx-video-mac/releases).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **mlx-community LTX-2.5 6-bit / MXFP4 MLX builds** | 2026-11-22 | new pack tiers between the q4 default and q8 ([mlxradar](https://mlxradar.com/news); pack family table in [ltx-2-mlx README](https://github.com/dgrauet/ltx-2-mlx): q8 ~75 GB "recommended", q4 ~47 GB "lower quality") | **trial** — the module default is `ltx-2.5-q4` (`portal/modules/media/tools/video_mlx_mcp.py:65,86`), the lowest-quality tier; a 6-bit pack is the obvious quality step if it fits the 64 GB budget with `--low-ram`. File: the pack table at `video_mlx_mcp.py:82-86` + host install |
| **ltx-2-mlx 0.17.0/0.18.0** (host tooling, in window) | 10-20/10-22 | 0.18.0 syncs upstream v1.5.0: `--refine-audio` on two-stage, replace/guide image bindings (multi-anchor I2V), retake/extend exports, **DFR spatial tiling ~2× faster at 1536×1024** | **adopt (host layer)** — wrapper passes CLI args through; verify host is ≥0.18.0 and consider exposing `--image ... guide` multi-anchor in the tool surface. File: `portal/modules/media/tools/video_mlx_mcp.py` |
| **SANA-Video 2.5** (NVIDIA) | 2026-12 | 768p video **with synchronized stereo audio**, base + 4/8-step models, training+inference code, Apache-2.0 repo ([Sana news](https://github.com/NVlabs/Sana)); the Sana family advertises <8 GB VRAM deployment at 4-bit | **trial** — a small efficient audio+video family; on Mac it needs a new runtime (CUDA-first; no MLX port found). Cost: port/runtime work; judge against LTX-2.5 q4 which already gives audio+video locally |
| **SANA-Video 2.0 5B 4-step preview** | 2026-09-09 | 720p in 4 denoise steps, 5 s / 8 s outputs | folded into the SANA-Video trial above |
| **SoL-Refiner** (NVIDIA) | 2026-09 | one-step low-res→high-res refinement for **LTX-2.3** and MiniMax-H3 drafts | **trial (low)** — would slot after the incumbent's first stage; CUDA-first, no Mac port found. Cost high; benefit only if the 480p→1080p step matters |
| **HappyWan (Wan 4.0)** via fal | 2026-12-07 | 45 s clips, ≤70 references; weights not published; Wan ≥2.5 closed (VDF 11-04: no Wan-AI HF weights past 2.2) | **ignore — cloud-only/no local weights**; incumbent's Wan fallback (Wan2.2-TI2V-5B, Apache 2.0) remains the newest open Wan |
| **FLUX 3.1 Video** (BFL) | 2026-12-09 | API launch; enterprise weight licensing only | **ignore — cloud-only/no local weights** (first sweep said the same) |
| **MiniMax-H3 video** | window (image sibling 11-10; Sol-H3 single-GPU 10) | Draw Things October benchmark runs quantized H3 on Macs from a 24 GB M4 Pro (VDF); ~144 GB BF16 pack otherwise | **trial (low)** — quality upside, but headless integration means a new runtime (Draw Things is a GUI app); LTX-2.5 already covers audio+video at known memory. Cost: runtime + quantized pack sourcing |
| **HunyuanVideo 1.5** | 2025-11-21, outside window | 8.3B; unofficial PocketAI MLX port (Q4 14.31 GB) exists; rapid-mlx serves it on 64 GB Macs | **checked — nothing new in window; ignore** — silent clips, territorial licence (excl. EU/UK/KR), no official Mac path |
| SkyReels V3 / Mochi / CogVideoX | V3 2026-01-29, others 2024-25 — outside window | no Mac path for V3 (jutsustudio); no releases in window | **checked — nothing in window** |

Coverage row (Video): incumbent ltx-2-mlx + LTX-2.5 q4 pack (`portal/modules/media/tools/video_mlx_mcp.py`) · sources: ltx-2-mlx releases, mlx-community pack card, mlxradar, NVlabs/Sana, TNW/DigitalTrends (HappyWan), outputweekly, VDF, aiwiki, jutsustudio, rapidmlx, BFL notes, ltx-video-mac · items in window: 6-bit/MXFP4 packs, 0.17/0.18.0, SANA-Video 2.0-preview/2.5, SoL-Refiner, HappyWan, FLUX 3.1 Video, H3 · verdicts above.

### Area 3 — Music / audio generation (incumbent: ACE-Step 1.5 XL-Turbo)

Incumbent (file:line): ACE-Step 1.5 at `~/.portal5/music/ACE-Step-1.5`, DiT `acestep-v15-xl-turbo` +
LM `acestep-5Hz-lm-1.7B` (`scripts/proofs/media_screen_catalog.yaml:11,214-215`; screen settings
line 182: 30 s canvas, 48 kHz stereo, 8 steps), MiniMax fallback (`scripts/update_grafana_acceptance.py:56`).

Sources checked: [ACE-Music/ACE-Step-1.5 GitHub + HF card](https://huggingface.co/ACE-Music/Ace-Step1.5), [Moonbox MLX builds news 2026-12-03](https://guthlabs.ai/news/story/moonbox-ace-step-1-5-turbo-mlx-music-2026-12-03), [creativeainews 12-model licence audit 2026-10-14](https://www.creativeainews.com/articles/best-open-source-ai-music-models-2026/), [raomusic roundup 2026-12-04](https://www.raomusic.com/blog/best-open-source-ai-music-generator), [Stable Audio Nov release notes](https://stability.ai/guides/whats-new-in-stable-audio-november-2026-release-notes), [DiffRhythm2 HF](https://huggingface.co/ASLP-lab/DiffRhythm2) + [xiaomi-research repo](https://github.com/xiaomi-research/diffrhythm2), [songcreator.pro](https://songcreator.pro/blog/best-open-source-ai-music-models).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **YuE2** (M-A-P) | weights 2026-09-09 — two days *before* the window opens; its adoption wave (31 community derivatives in 30 days) is in-window | 3B full-song-with-vocals model; weights **CC BY-NC 4.0** (moved *backwards* from YuE v1's Apache-2.0); "current high-water mark for open music" (songcreator); headline win needs best-of-N sampling; 71 s for a 3.6-min song on RTX 4090, 24 GB GPU recommended; in 4 of 5 creator apps | **trial (edge)** — the only quality challenger to the incumbent near this window; NC fits personal local use. Cost: new runtime (ComfyUI/audio.cpp paths exist; PyTorch-MPS unproven). File: `:8912` music MCP model table (`portal/modules/music/`) |
| **ACE-Step 1.5 — licence clarification** | 2026-11-09 | vendor confirmed weight commercial-use in HF discussion; GitHub code MIT; HF weights repo still missing its LICENSE file as of 11-26 (nagiworld build log) | **keep incumbent, note** — nothing to change in Portal; the missing weights-side licence file is tracked upstream |
| **Moonbox prebuilt MLX ACE-Step 1.5 Turbo packs** | 2026-12-03 | 8-bit 7.42 GB (13 GB peak) vs bf16 10.22 GB (16 GB); text+conditioning encoders moved to MLX; loses cover/repaint/LoRA tooling; 4/6-bit experimental | **trial (low)** — smaller resident footprint for the music seat; only if cover/repaint/LoRA are not needed. File: host music install under `~/.portal5/music/`, catalogue `scripts/proofs/media_screen_catalog.yaml` |
| **Magenta RealTime 2** (Google) | listed 2026-10-14 audit | 2.4B + 230M instrumental models, CC BY 4.0 weights, real-time steerable streaming generation, runs on-device | **trial (low)** — a genuinely new capability class (live-steerable music) Portal has no equivalent for; would be a new tool on `:8912`, not a seat swap |
| **MiniMax Music 3** (incumbent fallback) | 2026-08-07, outside window; +3 community models in window | Community licence: commercial use requires machine-generated disclosure; $20M-revenue clause | **keep** — status unchanged; not re-ranked |
| Stable Audio Nov "release notes" | 2026-11-04 | hosted workspace/apps features; no new open weights (Stable Audio 3 was May 2026) | **ignore — cloud-only** |
| DiffRhythm 2 | 2025-10-30, outside window; paper v3 2026-02-03 | Apache 2.0, block flow matching; instrumental mode still on its to-do list (raomusic) | **checked — nothing new in window** |
| MusicGen | 2023; CC BY-NC | most-downloaded but no creator-app support, no vocals | **ignore — worse than incumbent on evidence** |
| HeartMuLa | date not confirmed in sources | Apache 2.0, 3B, vocals in 5 languages | **trial (low), date unverified** — flag for the daily sweep |

Coverage row (Music): incumbent ACE-Step 1.5 xl-turbo + 5Hz-LM-1.7B (`scripts/proofs/media_screen_catalog.yaml`) · sources: ACE-Step GitHub/HF, Moonbox news, creativeainews audit, raomusic, Stability notes, DiffRhythm2, songcreator · items in window: YuE2, licence clarification, Moonbox MLX packs, Magenta RealTime 2, Stable Audio cloud notes · verdicts above.

### Area 4 — Speech TTS (incumbent: mlx-audio host server :8918)

Incumbent (file:line): host job `com.portal5.mlx-speech` :8918 (`config/portal.yaml` `host_jobs`),
voice cloning Higgs Audio v2 + Kokoro narration via mlx-audio (`pyproject.toml:60`),
`mlx-audio>=0.4.8` (`pyproject.toml:157`).

Sources checked: [mlx-audio releases](https://github.com/Neywa-Labs/mlx-audio/releases) (v0.6.4→v0.6.10, 11-02→12-07, all in window), [mlx-audio README model table](https://github.com/Blaizzy/mlx-audio), [doesitrun mlx-audio page](https://doesitrun.ai/apps/mlx-audio/), [AssemblyAI TTS licence table 11-18](https://www.assemblyai.com/blog/free-open-source-text-to-speech), [aiwiki open-weight TTS 11-19](https://aiwiki.ai/wiki/best_open_weight_tts_models), [gpuwerk TTS speed table 11-07](https://gpuwerk.com/blog/open-source-tts-models/), [ondalabs 10-17](https://ondalabs.app/blog/best-open-source-tts-models), [quantacloud 11-12](https://quantacloud.net/guides/open-source-tts-models).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **mlx-audio v0.6.4→v0.6.10** (incumbent runtime, 7 releases in window) | 11-02→12-07 | new models: Higgs Audio **v3** prefill perf (0.6.4), Audio8-TTS-Realistic 0.6B (0.6.4), ZONOS3-Mini (0.6.6), native **Reverb TTS** (0.6.7), seeded server TTS (0.6.7), **HunyuanVideo-Foley XXL video-to-audio** (0.6.9), Cohere Transcribe 2/Nano STT (0.6.10); Kokoro vocoder fusion + long-sentence splitting; qwen3_tts quantized-embedding loading; Chatterbox Turbo ref-audio isolation fix | **adopt (host layer)** — floor is 0.4.8; the seat's own speech path benefits from the perf/normalizer fixes without config change. File: host `mlx-audio` install; `pyproject.toml:157` floor optionally raised |
| **Higgs Audio v3** (`bosonai/higgs-audio-v3-tts-4b`, 4B, 100 languages, inline control tokens) | in mlx-audio by 0.6.4 (model release date not stated in fetched pages) | successor to the seated cloning voice (v2) | **trial** — swap the cloning voice on `:8918` and A/B against v2; cost is a model id change in the host speech config, plus a live voice-quality check |
| **Chatterbox retired** | notice added 2026-11-04 | "As of August 2026, Chatterbox is retired research and is no longer maintained" (README notice, aiwiki events table) | **status change — record** — Portal carries Chatterbox in the mlx-audio roster; keep using it only as a frozen model, plan its replacement (Higgs v3 / Qwen3-TTS) |
| **Qwen3-TTS** (0.6B/1.7B, Apache-2.0, 3-second clone, streaming, VoiceDesign creates a voice from a text description) | 2026-01-22, outside window; in-window: mlx-audio qwen3_tts fixes (11-23), faster-qwen3-tts CUDA-graph runtime (PyPI 10-05) | permissive multilingual cloning with voice *design* | **trial (low)** — the VoiceDesign variant is a capability Higgs lacks; cost is a new model beside Kokoro/Higgs in the :8918 roster |
| **MOSS-TTS v1.5** (8B, Apache-2.0, 31 languages, realtime variant) | 2026-09-06 — days *before* the window opens; mlx-audio MOSS-TTS tooling fixes are in-window | streaming + cloning | **trial (low, edge)** — 8B is heavy for a side voice; only if multilingual streaming cloning is needed |
| **Ming-3.0-tts-0.5B** (inclusionAI, MIT) | HF repo 2026-09-22 | 0.5B, 7 languages + 2 Chinese dialects; Ming Omni TTS variants add speech/music/event generation | **trial (low)** — the Omni variant's one-model speech+music overlap is the interesting part; quality unproven on any board I fetched |
| F5-TTS 1.2.0 | 2026-11-26 | inference/training fixes; weights stay **CC-BY-NC-4.0** (Emilia data) | **ignore — worse than incumbent on evidence for cloning** (Higgs/Qwen3-TTS are permissive and stronger); NC also blocks any future commercial use |
| VibeVoice-Realtime-0.5B | 2025-12-03, outside window | MIT tag but card limits to research use | **checked — nothing new in window** |
| Dia / Dia2, Sesame CSM, Orpheus, Kokoro, Piper, NeuTTS Air | Dia2 repo 2025-11; CSM quiet since 2025-05; Orpheus 2025-12; Kokoro stable v1.0 (2025-01); Piper active 11-11; NeuTTS Air 2026-07-22 (outside) | no in-window weight releases | **checked — nothing new in window** (Kokoro stays the narration incumbent) |

Coverage row (Speech TTS): incumbent mlx-audio host server :8918 (Higgs v2 cloning, Kokoro narration) · sources: mlx-audio releases + README, doesitrun, AssemblyAI, aiwiki, gpuwerk, ondalabs, quantacloud · items in window: 7 mlx-audio releases, Higgs v3 availability, Chatterbox retirement, MOSS-TTS v1.5, Ming-3.0-tts, F5-TTS 1.2.0, Qwen3-TTS tooling · verdicts above.

### Area 5 — Transcription / ASR (incumbent: mlx-transcribe :8924 + faster-whisper fallback)

Incumbent (file:line): host mlx-transcribe :8924 (`config/portal.yaml` `host_jobs`); mlx-audio STT
with native word-level diarization (Sortformer via `mlx_audio.vad`, "no pyannote") and
faster-whisper as the non-Apple-Silicon fallback (`pyproject.toml:153-165`).

Sources checked: [mlx-audio releases](https://github.com/Neywa-Labs/mlx-audio/releases) (same window releases; STT items: Moonshine async decode 0.6.9, Parakeet RNNT reuse 0.6.7, streaming conv-state fix 0.6.9, Cohere Transcribe 2/Nano 0.6.10), [swaroop.se ASR watchlist 10-28](https://swaroop.se/watchlist/the-model-is-now-the-easy-part-of-speech-recognition/), [gpuwerk DGX-Spark ASR guide 11-07](https://gpuwerk.com/dgx-spark/guides/speech-to-text-on-dgx-spark/) (Open ASR board read 11-06), [digitalapplied Nemotron-Transcribe comparison 10-30](https://www.digitalapplied.com/blog/nemotron-3-5-transcribe-vs-whisper-parakeet), [fermionresearch STT table 11-13](https://www.fermionresearch.com/speech/best-open-source-speech-to-text-model/), [dograh voice-agent STT guide 11-05](https://www.dograh.com/hub/blogs/open-source-stt-models), [northflank 10-15](https://northflank.com/blog/best-open-source-speech-to-text-stt-model-in-2026-benchmarks/).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **NVIDIA Nemotron 3.5 Transcribe 30B-A4B** | 2026-10-28 | open weights, OpenMDW-1.1; 40 transcription / 31 translation languages; **speaker attribution up to 8 speakers in 13 languages**; 1-hour recordings; best open English WER on Open ASR board (6.10-6.13%, rank 9, RTFx ~473 on H200); reference hardware 1×H100; 34B total / ~4.3B active | **trial** — it bundles the three things Portal splits today (ASR + translation + diarization) and beats the small incumbents on the independent board. Cost: weights ~34B need quantization for 64 GB (q4 ≈ 20 GB), CUDA-first runtime (mlx-audio lists Canary/Parakeet but I found no Nemotron-Transcribe MLX port — port work is the trial's cost). File: `:8924` host job model table |
| **Qwen3-ASR-1.7B(-hf)** | date not stated on fetched pages (HF board rows active Nov) | Apache 2.0, 30 languages + 22 Chinese dialects, WER 6.14-6.15% (rank 10, RTFx 836), streaming via vLLM | **trial (low)** — small, permissive, near-top; fits beside the incumbent with little memory. Verify release date + MLX path first |
| **Parakeet-derivatives: Phonon-2.5 (156 MB), Fluid Speech Mini (253 MB)** | 2026-10 | CC-BY-4.0 distills of Parakeet v3; Phonon beats v3 on 14/25 languages at 1/16 size; Fluid Mini beats v3 English (4.54% vs 4.86%) and in noise (10.9% vs 20.4%) | **trial (low)** — tiny footprint for the transcribe seat; quality claims are the labs' own runs (FLEURS) |
| **Distil-Whisper large-v3.5** (756M) | in mlx-audio model table; HF release date not fetched | English, quality tier 85 on doesitrun | **trial (low)** — mlx-audio-native, drop-in candidate for the fallback slot |
| **Voxtral 3** (Mistral) | 2026-10-20 | API + self-host claim, but v3 weight publication unconfirmed; killer feature is **context biasing** (word-list: key-phrase recall 81%→95%, Mistral's own test) | **trial (low), weights unverified** — if v3 weights publish, the biasing feature is the trial's point; otherwise **ignore — cloud-only** |
| Cohere Transcribe 2 / Nano | added to mlx-audio 2026-12-07 | new STT models in the incumbent runtime | **trial (low)** — screen in the existing :8924 runtime |
| Parakeet realtime EOU 120M | in window (dograh table) | streaming end-of-turn, 80-160 ms, NVIDIA Open Model License | **ignore** — realtime voice-agent turn-taking; Portal has no live voice loop |
| Parakeet TDT 0.6B v3, Canary-Qwen 2.5B, Whisper large-v3(-turbo), Granite Speech | v3 2025-08-14; others 2025/early-2026 | incumbents/near-incumbents on the Open ASR board | **checked — no new weights in window** (Parakeet v3 remains the mlx-audio STT default tier) |

Coverage row (Transcription/ASR): incumbent mlx-audio STT + Sortformer diarization + faster-whisper fallback (`pyproject.toml:153-165`, :8924 host job) · sources: mlx-audio releases, swaroop.se, gpuwerk, digitalapplied, fermionresearch, dograh, northflank · items in window: Nemotron 3.5 Transcribe, Qwen3-ASR board rows, Phonon-2.5, Fluid Mini, Distil-v3.5, Voxtral 3, Cohere Transcribe 2 · verdicts above.

### Area 6 — OCR / documents (incumbent: Docling + Tesseract OCR MCP)

Incumbent (file:line): `docling>=2.156.0` (`pyproject.toml:130`) used by the documents path
(`portal/modules/research/tools/rag_mcp.py` `DocumentConverter`, `portal/platform/retrieval/chunking.py`
`HybridChunker`); OCR MCP :8940 = Tesseract + PyMuPDF, opt-in
(`portal/modules/ocr/tools/ocr_mcp.py:24-27`, `TESSERACT_BIN`/`OCR_TESSERACT_LANGS` env).

Sources checked: [PaddleOCR-VL-1.8 HF card (2026-12-03)](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8), [deploygpu pipeline-vs-model guide 11-12](https://deploygpu.ai/guides/document-ocr-models), [gpuwerk 14-model table 11-07](https://gpuwerk.com/blog/best-local-ocr-models/), [koncile top-10 09-15](https://www.koncile.ai/en/ressources/10-open-source-ocr-tools-you-should-know-about), [paddleocr.dev compare (PyPI versions)](https://paddleocr.dev/compare), [quidproquo parsing-layer audit (HF data 11-23)](https://quidproquo.cc/posts/ai/2026-08-06-document-parsing-layout-ocr-en/), [tinyanalysis OCR board](https://tinyanalysis.com/ocr), plus Docling releases via the first sweep (2.157.0, 12-08).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **PaddleOCR-VL-1.8** (Baidu, 0.9B, Apache-2.0) | 2026-12-03 | OmniDocBench v1.6 **97.44 — top of the board** (vs Gemini 4 Argon / GPT-6 Astra / Claude Opus 5.5 in its comparison); PP-DocLayoutV4 fixes photographed/deformed pages via geometry estimation + rectification; rare-character 1−CER 47.92→98.91; 4.34 pages/s on one A100; document-level reconstruction (MPDocBench 79.02→87.80) | **trial** — the strongest open document parser, tiny (1.9 GB), permissive, and its deformed-page rectification targets exactly what a Tesseract :8940 path does badly. Cost: vLLM recipe is CUDA; at 0.9B a PyTorch CPU/MPS path is plausible. File: `portal/modules/ocr/tools/ocr_mcp.py` (second engine beside Tesseract) or the documents ingest chain |
| **MiniCPM-OCR 1.0** (1.3B, Apache-2.0) | 2026-10 | OmniDocBench 96.44 official, 299K monthly downloads | **trial (low)** — same class as PaddleOCR-VL-1.8; screen against it |
| **OXR-1.0** (1.53B) | 2026-10 | OmniDocBench 97.03, olmOCR-Bench 87.8 (self-reported); custom Apache-based licence, paid above $2M | **trial (low)** — top score on gpuwerk's table; licence fine for personal use; self-reported bench numbers are the caveat |
| **LightOnOCR-3-4B / -0.8B** (Apache-2.0) | 2026-10-08 | olmOCR-Bench 86.3 / 85.5 (Datalab rerun 85.4) — English PDFs | **trial (low)** — English-corpus specialists; no OmniDocBench row |
| **Unlimited OCR 2** (3.34B, MIT) | 2026-10 | parses hundred-page documents **in one pass** | **trial (low)** — the single-pass whole-document capability is new; predecessor scored 94.00 |
| **Surya OCR 2.5** (0.69B) | 2026-10 | olmOCR-Bench 83.7 self; Rail-M free under $5M | **trial (low)** |
| **Docling 2.150.0→2.157.0** (incumbent pipeline) | through 12-08 | steady releases; 2.157.0 bullets judged not the compliance-extractor gap by the first sweep | **keep** — floor already ≥2.156.0; nothing to change |
| **MinerU 4.x** (4.2.1→4.3.0, in window) | 11-11→12-01 | parsing pipeline with quality tiers; **basic tier runs on CPU**; MinerU2.5-Pro weights Apache-2.0 (tool repo adds attribution + $20M-monthly-revenue clauses) | **trial (low)** — alternative to Docling if the layout gap persists; the extra licence terms are acceptable for personal use |
| **PaddleOCR 3.8.0 / marker 2.2.0** | 12-03 / 11-27 | routine releases; marker weights Rail-M free under $5M | **checked — routine** |
| GLM-OCR (Jan), DeepSeek-OCR 2 (Jan), olmOCR-2 (Oct 2025), HunyuanOCR (Nov 2025), TeleOCR (Aug), OvisOCR2 (Jul), dots.ocr (Mar) | outside window | no new weights from these families in window | **checked — nothing new in window** |

Coverage row (OCR/documents): incumbent Docling ≥2.156 (documents/rag) + Tesseract :8940 (`portal/modules/ocr/tools/ocr_mcp.py`) · sources: PaddleOCR-VL-1.8 card, deploygpu, gpuwerk, koncile, paddleocr.dev, quidproquo, tinyanalysis · items in window: PaddleOCR-VL-1.8, MiniCPM-OCR 1.0, OXR-1.0, LightOnOCR-3, Unlimited OCR 2, Surya 2.5, Docling/MinerU/marker/PaddleOCR releases · verdicts above.

### Area 7 — RAG / embedding / rerank (incumbent: LanceDB + EmbeddingGemma 2 + Qwen3-VL reranker)

Incumbent (file:line): LanceDB `>=0.37.1` store (`pyproject.toml:136`,
`portal/platform/retrieval/store.py:17`); EmbeddingGemma 2 via the VL-compatible surface
`:8946/vl`, 768-d (`portal/platform/retrieval/embedding.py:5`, host job `com.portal5.eg2-embedding`
in `config/portal.yaml` `host_jobs`; seat id `google/embeddinggemma-2` at `config/backends.yaml:1200`);
Qwen3-VL reranker :8942 (`scripts/vl-retrieval-server.py:1-39`); fusion τ=0.88 knee is the recorded
EG2 cutover setting (`portal/platform/retrieval/fusion.py:27-28`).

Sources checked: [maximem embedding survey, MTEB/RTEB read 2026-11-23](https://www.maximem.ai/blog/best-embedding-models-2026), [gpuwerk MTEB table 11-07](https://gpuwerk.com/blog/best-open-embedding-models/), [reranker.uk comparison 11-05/11-29](https://reranker.uk/guides/compare-rerankers), [Google EmbeddingGemma 2 tech report 11-17](https://blog.google/innovation-and-ai/technology/developers-tools/embeddinggemma-2-technical-report/), [iotdigitaltwinplm benchmark updates 11-14/11-17](https://iotdigitaltwinplm.com/open-source-embedding-models-benchmark-q2-2026/), [theaiengineering 11-19](https://theaiengineering.com/articles/best-embedding-models).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **EmbeddingGemma 2 technical report** (incumbent embedder) | 2026-11-17 (model announced 10-06, in window) | Apache-2.0 (moved from Gemma terms), 8,192-token input, one 768-d space for text/code/image/video/audio; 270M text backbone / 740M with all encoders | **keep + one ops check** — the card warns it **returns NaN or silently degraded embeddings in float16; run bf16/float32**. Verify `:8946` loads bf16 (it is the single embedder for memory, RAG, compliance and Bully, so a dtype slip would corrupt everything downstream) |
| **EmbeddingGemma 2 leaderboard reality** | boards read 11-07/11-23 | on MTEB's own runs it sits **below v1** (Eng v2 #60 at 0.6753 vs v1 #35 at 0.6967; English retrieval column 0.5133 vs 0.5569) — Google's card numbers are higher than the board's | **needs an A/B** — the seated choice was made by TASK_EG2_CUTOVER_V1 with a live instrument; the board-vs-card gap does not move it, but the float16 caveat above is checkable today |
| **Qwen3-Embedding-8B → RTEB #1** | board move during Nov (15th→1st; maximem 11-23) | Apache 2.0, 32K ctx, 4096-d Matryoshka; Qwen3-Reranker-4B is within 0.2 of the 8B reranker and leads multilingual/professional/structured retrieval in Jina's single-run table | **needs an A/B** — the strongest permissive challenger to the seated embedder; the 0.6B tier fits the :8946 memory budget trivially. Cost: index rebuild (dimension change) + a live retrieval A/B |
| **harrier-oss-v1 (27b / 0.6b, Microsoft, MIT)** | on boards 11-07 | #1 MTEB Multilingual v2 (74.27) at 27B; the 0.6b beats Qwen3-0.6B multilingual (69.01 vs 64.34) | **trial (low)** as written 2026-12-10. **Resolved 2026-12-20:** keep EmbeddingGemma 2; do not trial. See "Item 20 outcome" at the end of this file. |
| **Nemotron-3.5-Embed-8B** | 2026-10-20 | text **and image-document** embeddings in one model (text vectors identical to Nemotron-3-Embed-8B), OpenMDW-1.1 | **trial (low)** — a single-model answer to what Portal does with EG2-VL + Qwen3-VL today; needs an MLX path |
| **opensearch-neural-embed-v1** (598M) | 2026-11-06 | MTEB Eng v2 #6 — trained on ~half the board's tasks (contamination caveat, maximem) | **trial (low)** |
| **UltraBERT-Embed-150M** | 2026-10-10 | 151M, 768-d, 32K ctx, Apache 2.0 | **trial (low)** — micro tier |
| jina v5 (text/omni) | Feb/May 2026, outside window; weights **CC BY-NC 4.0** | strong sub-1B numbers are self-reported | **ignore — worse-than/no: NC weights + self-reported scores; incumbent permissive** |
| BGE-M3, Nomic v2, mxbai | no new text models (iotdigitaltwinplm status check) | — | **checked — nothing new in window** |
| LanceDB | release page not fetched this pass | incumbent store; Cognee case study (11-20) independently confirms LanceDB as the standard local file-store | **checked (indirect) — no release-level change recorded** |

Coverage row (RAG/embedding/rerank): incumbent LanceDB ≥0.37.1 + EmbeddingGemma 2 :8946 + Qwen3-VL reranker :8942 · sources: maximem, gpuwerk, reranker.uk, Google tech report, iotdigitaltwinplm, theaiengineering · items in window: EG2 launch+tech report, Qwen3-Embedding RTEB #1, harrier-oss, Nemotron-3.5-Embed, opensearch-neural, UltraBERT · verdicts above.

### Area 8 — Memory (incumbent: Portal graph-memory MCP :8920)

Incumbent (file:line): cross-conversation temporal knowledge graph with vector-seeded,
relation-expanded recall on LanceDB (`portal/platform/memory/memory_mcp.py:1-19`; `import lancedb`
line 17); fleet entry `portal-memory` :8920 (`config/portal.yaml` `mcp_fleet`). The flat-vector
path was already removed (TASK_MEMORY_GRAPH_OVERHAUL_V1, docstring line 8).

Sources checked: [Graphiti releases](https://github.com/getzep/graphiti/releases) (v0.32.1 11-24, **v1.0.0rc1 12-09**), [cognee releases](https://github.com/topoteretes/cognee/releases) (v1.6.7 11-06 → v1.6.11 11-26), [akitaonrails ai-memory comparison 11-30](https://github.com/akitaonrails/ai-memory/blob/main/docs/comparison.md), [LanceDB×Cognee case study 11-20](https://www.lancedb.com/blog/case-study-cognee), [xerj Letta-alternatives table 11-28](https://xerj.org/compare/letta-alternatives-2026), [dexio Mem0-alternatives 10-08/11-20](https://dexio.wiki/guides/mem0-alternatives/), [adityaarsharma star table 11-28](https://adityaarsharma.com/ai-memory-tools-compared/).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **Graphiti v0.32.x: Kuzu removed, embedded `RelateDriver`** | 2026-11-24 | graphiti now runs embedded (`relate-db`) without Neo4j/FalkorDB; group isolation + concurrent ingestion; v1.0.0rc1 (12-09, pre-release) makes group IDs mandatory | **trial (low)** — the embedded driver removes Graphiti's old "needs a graph database server" objection on a single Mac. Cost: Portal's :8920 already implements graph+vector recall on LanceDB, so the trial is a recall-quality A/B, not a capability gap |
| **Cognee v1.6.11: fully local stack** | 2026-11-26 | embedded SQLite + **LanceDB** + LadybugDB, local `pplx-embed-v1-0.6b` vectors, graph extraction via local GLiNER with **no LLM key**; Memify keeps memory fresh; SaaS connectors + 10+ harness plugins (1.6.11) | **trial (low)** — same store as the incumbent (LanceDB) makes the A/B cheap; no evidence it beats :8920 yet, so screen on the real corpus |
| **Mem0** core v2.2.1 / TS v3.3.1 | 2026-09-25 (core) | fact-extraction memory layer, Apache 2.0, 69.7k stars, most active | **trial (low)** — flat-fact shape, below what :8920 already does structurally; screen only if the graph path shows recall gaps |
| **Letta V1 server retired → Letta Code** | notice through 2026-11 | original repo frozen on `archive` branch; work continues in letta-code (v0.34.76, 11-30) | **status change — record** — no Portal action (Letta was never integrated); matters only as an ecosystem signal |
| Zep (hosted) | — | proprietary graph engine (Konig); hosted | **ignore — cloud-only** (Graphiti OSS row above covers the local path) |

Coverage row (Memory): incumbent Portal graph-memory MCP :8920 on LanceDB (`portal/platform/memory/memory_mcp.py`) · sources: Graphiti releases, cognee releases, ai-memory comparison, LanceDB case study, xerj, dexio, adityaarsharma · items in window: Graphiti embedded driver + 1.0rc1, Cognee local stack, Mem0 releases, Letta retirement · verdicts above.

### Area 9 — Research / browser (incumbent: SearXNG :8088 + portal-research :8922 + browser :8923)

Incumbent (file:line): SearXNG on :8088 (CLAUDE.md port roster; compose service), research MCP
`web_search_mcp.py` and browser MCP `browser_mcp.py` (`portal/modules/research/tools/`).

Sources checked: [VDF local-deep-research comparison 11-14](https://vdf.ai/blog/local-deep-research/), [LearningCircuit/local-deep-research v2.0.0 release 11-07](https://github.com/LearningCircuit/local-deep-research/releases/tag/v2.0.0), [k3llar harness survey 11-09](https://k3llar.com/writing/2026-11-09-harnesses-open-self-hosted.html), [apidog Firecrawl Local vs self-hosted 11-19](https://apidog.com/blog/firecrawl-local-vs-self-hosted/), [crawl4ai repo (v0.9.6, 11-20)](https://github.com/unclecode/crawl4AI), [searxncrawl.io 10-15](https://www.searxncrawl.io/), [firecrawl PR #5549 (SearXNG backend, merged 11-02)](https://github.com/firecrawl/firecrawl/pull/5549), [Tokenstrom MiroThinker 2.0 11-29](https://tokenstrom.com/posts/mirothinker-2-0-deep-research-on-a-24-gb-card-but-how-local-and-free-i/), [shandu PyPI 11-27](https://pypi.org/project/shandu/).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **Local Deep Research v2.0.x** (LearningCircuit, MIT) | 2026-11-07 (2.0.0), 11-28 (2.0.5) | FastAPI v2 rebuild; Ollama/SearXNG default; **ships an MCP server (stdio)**; egress scopes incl. "Private only" (local sources + socket-level guard); encrypted per-user stores; ~95% SimpleQA claim (Qwen3.6-27B/3090) | **trial** — it already speaks MCP and SearXNG (:8088 is the incumbent), so it bolts onto `portal-research` as a deep-research engine instead of replacing anything. Cost: container/host install + prompt-injection review (its own README warns fetched pages are untrusted input) |
| **GPT Researcher v3.8.0** (Apache 2.0) | 2026-11-09 | planner/executor/publisher agents; SearXNG retriever config; MCP client+server; ranked #1 citation quality on DeepResearchGym (85.36% precision, 90.82% recall — third-party eval) | **trial (low)** — the citation-quality number is the differentiator vs the incumbent single-loop research MCP |
| **MiroThinker-2.0-preview** (Apache 2.0) | 2026-11-29 | research-agent **model**: fine-tune of Qwen3.6-35B-A3B, 262K ctx; BrowseComp 46.3→72.8 under MiroMind's own cloud-assisted harness (Serper+Jina+DeepSeek summarizer); GGUF 10.5–71.1 GB, UD-IQ4_XS ≈18.2 GB | **trial** — a seat-shaped research model on a base family Portal already carries (`hf.co/unsloth/Qwen3.6-35B-A3B-GGUF`, `config/backends.yaml:37`); benchmark numbers are vendor-harness with cloud helpers, so the trial must measure with Portal's own SearXNG loop. Files: `config/backends.yaml` (new oMLX/GGUF entry) + `config/bench_workspaces.yaml` (eval lane) |
| **Shandu v4.0.0** (MIT) | 2026-11-27 | staged research agent with **post-write citation audit** (strips citations the source does not support, in code) + source-credibility scoring | **trial (low)** — the citation-audit stage is a mechanism Portal's research/compliance receipts could borrow even without adopting the harness |
| **Firecrawl Local** (Rust single binary, AGPL-3.0) | 2026-11-18 | scrape/crawl/map to Markdown over the v2 API on localhost:3002, no DB/queue; search routes hand off to cloud unless `FIRECRAWL_CLOUD=off` (then disabled) | **trial (low)** — crawl backend only; keep `FIRECRAWL_CLOUD=off` to honour the zero-cloud value; search stays SearXNG |
| **crawl4ai v0.9.6** (Apache 2.0) | 2026-11-20 | ARM64 Docker images, REST `/md /crawl /screenshot /pdf`, built-in MCP server, self-host docs | **trial (low)** — alternative crawl backend for deep-research runs |
| **searxNcrawl** (MIT) | updated 2026-10-15 | MCP server composing **SearXNG + Crawl4AI**: search via own instance, crawl/site-crawl/authenticated-crawl to Markdown, STDIO+HTTP | **trial (low) / new-module candidate** — it composes exactly the two incumbents Portal runs |
| **Firecrawl self-hosted gains a SearXNG search backend** | PR merged 2026-11-02 | self-hosted Firecrawl can use SearXNG for its search route | **checked — context** (only relevant if Firecrawl is adopted) |
| **DeerFlow 2 v2.2.0** (MIT) | 2026-11-04 | another open research harness (DuckDuckGo/Tavily/SearXNG) | **trial (low)** — crowded field; LDR and GPT Researcher lead it |
| SearXNG core | no release page fetched this pass | remains the search backbone every tool above integrates | **checked (indirect) — no release-level change recorded** |
| Obscura | not found in this pass | — | **checked — nothing surfaced** (name may be stale; the daily brief should name the repo) |
| LangChain Open Deep Research | archived, last push 2026-08-10 | — | **checked — archived, ignore** |
| Open WebUI agentic search v0.13.3 | 2026-11-08 | `search_web`/`fetch_url` agent loop in OWUI itself | **inert for this lane** — OWUI is pinned at v0.14.0 (deploy/portal-5/Dockerfile.openwebui:7), newer than 0.13.3 |

Coverage row (Research/browser): incumbent SearXNG :8088 + research/browser MCPs (`portal/modules/research/tools/`) · sources: VDF, LDR release, k3llar, apidog, crawl4ai, searxncrawl, firecrawl PR, tokenstrom, shandu PyPI · items in window: LDR 2.0.x, GPT Researcher 3.8.0, MiroThinker-2.0, Shandu 4.0.0, Firecrawl Local, crawl4ai 0.9.6, searxNcrawl, DeerFlow 2.2.0 · verdicts above.

### Area 10 — Security / detection / redteam / netforensics / binresearch

Incumbents (file:line): pySigma `>=0.11` + backend/pipeline plugins + `yara-python>=4.5`
(`pyproject.toml:72-80`); detection MCP backends splunk/elasticsearch/kql
(`portal/modules/detection/tools/detection_mcp.py:50-52`); Splunk integration + security review
service :8943 (host) + detections :8932 + netforensics :8941 (pcap) + binresearch :8930 (radare/rizin
references in `portal/modules/binary_research/`); mitre catalog embedded in the security module
(see Area 11).

Sources checked: [pySigma releases](https://github.com/SigmaHQ/pySigma/releases) (v2.1.1 11-22 → v2.4.0 12-05, five in window), [YARA-X releases](https://github.com/VirusTotal/yara-x/releases) (v1.24.0 11-20, v1.25.0 11-26) + [cybertoolchain YARA-X history](https://cybertoolchain.io/tools/yara-x/), [Malcolm v26.12.0 (CISA) 12-04](https://github.com/cisagov/Malcolm/releases/tag/v26.12.0), [aiengineering RE-tool versions table (read 10-14)](https://aiengineeringfromscratch.com/learn/tools-and-protocols/the-reverse-engineering-landscape), [SRE-Bench (Columbia DAPLab/Vals AI, updated Oct 2026)](https://daplab.cs.columbia.edu/benchmarks/sre-bench/), [Sec-ACE launch blog 12-02](https://blogs.cisco.com/ai/cisco-foundation-ai-sec-ace-measuring-cybersecurity-agents), [CTI-REALM unconstrained study, arXiv 2610.14180, 10-09](https://doi.org/10.48550/arxiv.2610.14180), [Foundation-Sec-8B-Reasoning tech report](https://arxiv.org/html/2601.21051v1), [Prompt20 cyber leaderboard 10-31](https://data.prompt20.com/leaderboard/cybersecurity).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **pySigma v2.1.1→v2.4.0** (incumbent dependency) | 11-22→12-05 | five releases in window (OR-linked detection items preserved in `to_plain()`, matcher log routing, more) | **adopt (dep floor review)** — pin floor is `>=0.11` (`pyproject.toml:72`) while the release line found is 2.x; a live Sigma-conversion probe (`convert_sigma` against the three backends) should confirm the 2.x API before the floor moves. File: `pyproject.toml:72` + `portal/modules/detection/tools/detection_mcp.py:57` |
| **YARA-X v1.24.0/v1.25.0** (Rust rewrite) | 11-20 / 11-26 | PE/ELF module constants; `has_string`/`has_method`/`has_class` in the language | **trial (low)** — incumbent is `yara-python>=4.5` (`pyproject.toml:80`); YARA-X's value is scan speed on binary triage; cost is a Python-binding/CLI swap in the binary-research path |
| **RE tool updates: Ghidra 12.1.4 (09-21), radare2 6.2.4 (10-05), angr 10.0.3 (10-10)** | window | headless `analyzeHeadless`/`r2`/`angr.Project` all current; rizin 0.9.1 (06-29) unchanged | **adopt (host tools)** — binresearch shells out to these; keep them current, no repo change expected |
| **Malcolm v26.12.0** (CISA) | 2026-12-04 | Zeek+Suricata+Arkime network-analysis suite, rolling release | **trial (low)** — heavyweight; only if the pcap-based :8941 netforensics module needs full-session dashboards. Cost: a multi-container stack on the host |
| **SRE-Bench** (agentic reverse-engineering benchmark) | updated 2026-10 | 19 private programs, 1,572 graded tasks, contamination-free; open models score near-floor (DeepSeek-V4.1-Flash 0.85/6, GLM-5.2 0.21/6; closed GPT-6-Astra 5.55/6) | **trial (instrument)** — the only honest way to measure a binresearch-seat upgrade; per MODEL_SEAT_PROCESS it runs only when a seat decision depends on it. Note: **no open-weight model scores meaningfully** — evidence that the incumbent binresearch seat's ceiling is tool-assembly, not model knowledge |
| **Sec-ACE** (Cisco Foundation AI) | 2026-12-02 | open benchmark: 850 CTF challenges + exploitation/intrusion/remediation tracks | **already tracked** — `docs/research/SEC_ACE_DEFENSE_TRIAL_20261206.md`; status unchanged, not re-researched |
| **CTI-REALM study: open-weight ≈ closed at <1/10 cost given enough turns** | 2026-10-09 | 26 models under one harness; checkpoint scores confounded by message limits; stage-level metrics suggest **per-stage model routing** | **inert (evidence)** — supports Portal's existing per-seat routing design; no component change |
| Foundation-Sec-8B-Reasoning | 2026-01-28, outside window | CTIBench-RCM 75.3% (#1); Apache-2.0+Cisco changes | **checked — nothing newer in window** (first sweep said the same) |
| Zeek / Suricata / Velociraptor standalone releases | no release page fetched this pass | no signal beyond Malcolm's bundle | **checked (indirect)** |

Coverage row (Security cluster): incumbents pySigma stack + yara-python + rizin/radare + Splunk + review :8943 · sources: pySigma/YARA-X/Malcolm releases, RE-tools table, SRE-Bench, Sec-ACE, CTI-REALM, Prompt20 · items in window: pySigma ×5, YARA-X ×2, Ghidra/radare2/angr, Malcolm 26.12.0, SRE-Bench, Sec-ACE, CTI-REALM study · verdicts above.

### Area 11 — Vulnintel / MITRE / ICS-OT

Incumbents (file:line): vulnintel MCP over NVD/EPSS/KEV/OSV feeds
(`portal/modules/vulnintel/tools/vulnintel_mcp.py` — cve/epss/kev/nvd/osv references); mitre MCP with
embedded ATT&CK Enterprise subset + ICS STIX catalog regenerated by
`scripts/refresh_mitre_ics_catalog.py` (`portal/modules/security/tools/mitre_mcp.py:247-258`);
icsot MCP :8936 (pcap references in `portal/modules/icsot/`); detections :8932.

Sources checked: [ATT&CK updates page (v20, Oct 13 2026)](https://attack.mitre.org/resources/updates/), [attack.mitre.org changelog (v20.1, 11-05)](https://attack.mitre.org/resources/changelog), [SecSIG field guide, fetched 11-25](https://secsig.org/research-library/security-operations/mitre-frameworks-field-guide/), [0dayNews KEV change log (live through 12-10)](https://0daynews.com/kev-changes/), [SEPSES catalog counters](https://sepses.org/cskg), [cve.bz API](https://cve.bz/cve/api).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **ATT&CK v20 → v20.1** (the brief asked "v18?" — v18 was Oct 2025; current is v20.1) | 10-13 / 11-05 | new Campaigns incl. **attacks on U.S. water utilities** and an AI-assisted breach; **AI-focused and AI-enabled techniques** in Enterprise; new ICS execution/C2 techniques; ICS Detection Strategies gain platform+Asset context; Mobile technique un-deprecated | **adopt (data refresh)** — regenerate the embedded ICS catalog against the v20.1 STIX bundle and re-read the Enterprise subset. File: `scripts/refresh_mitre_ics_catalog.py` → `portal/modules/security/core/siem/mitre_ics_techniques.json`; the detections/mitre MCPs read it eagerly (`mitre_mcp.py:254-258`) |
| **CWE 5.0** (Schema 8.0) | 2026-10-28 | 16 new weaknesses, 3 views, **explicitly breaking** — MITRE tells integrators to review schema before updating | **trial** — vulnintel maps CVE→CWE (NVD feed carries `problemTypes.cweId`); a 5.0 schema change can silently break CWE parses. Cost: run vulnintel against a 5.0 sample before feeds roll. File: `portal/modules/vulnintel/tools/vulnintel_mcp.py` |
| CAPEC 3.9 | unchanged since 2023-01-24 | no new release (559 non-deprecated patterns) | **checked — nothing new** |
| **D3FEND 1.6.0** | 2026-08-31 — 11 days before the window opens | still mapped to ATT&CK v19 (v20 drift noted by secsig) | **checked — nothing in window** |
| **KEV / NVD / EPSS feeds** | continuous | 181 KEV additions since 2026-10-21 (0dayNews monitor); NVD publishing hundreds of records/day (SEPSES counters); no API-breaking change surfaced | **checked — no API change; vulnintel ingestion unchanged** |
| cve.bz aggregator (CVE+EPSS+KEV API, ships an MCP tool) | live | third-party aggregator API | **inert** — Portal already queries the primary feeds directly |
| CISA ICS advisories tooling | nothing surfaced in this pass | — | **checked — nothing found** (the ATT&CK ICS content above is the material ICS item) |

Coverage row (Vulnintel/MITRE/ICS-OT): incumbents vulnintel feeds + embedded ATT&CK/ICS STIX (`mitre_mcp.py:247-258`) · sources: ATT&CK updates/changelog, SecSIG guide, 0dayNews KEV, SEPSES, cve.bz · items in window: ATT&CK v20/v20.1, CWE 5.0, KEV steady-state · verdicts above.

### Area 12 — Compliance

Incumbents (file:line): OSCAL 1.2.3 assessment export (`portal/modules/compliance/core/oscal_export.py:12`);
NIST 800-53 corpus in the compliance module; compliance eval store :8948 (host job
`com.portal5.compliance-mcp-eval`, `config/portal.yaml` `host_jobs`); compliance MCP :8937.

Sources checked: [oscal-content releases (v1.6.0, 10-22)](https://github.com/usnistgov/oscal-content/releases), [NIST SP 800-53 rev5 OSCAL catalog yaml (5.2.0, oscal-version 1.2.3, last-modified 2026-10-22)](https://raw.githubusercontent.com/usnistgov/oscal-content/main/nist.gov/SP800-53/rev5/yaml/NIST_SP-800-53_rev5_catalog.yaml), [compliance-trestle v5.2.2 (12-08)](https://github.com/oscal-compass/compliance-trestle/releases/tag/v5.2.2), [NERC weekly regulatory updates Nov 30–Dec 6 2026](https://www.nerc.com/globalassets/programs/compliance/bulletins/2026_11_30_weeklyregulatoryupdates.pdf), [NIST SP 800-53 5.2.0 announcement](https://csrc.nist.gov/News/2025/nist-releases-revision-to-sp-800-53-controls), [NERC↔800-53 OLIR mapping 2026](https://www.nerc.com/globalassets/who-we-are/standing-committees/rstc/swg/nist-sp800-53r5.2-to-nerc-cip-olir-mapping-presentation.pdf).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **OSCAL Content 1.6.0** | 2026-10-22 | NIST publications refreshed **in OSCAL v1.2.3**: SP 800-53 v5.2.0, CSF v2, SP 800-172 rev3, AI 100-1 v1 | **adopt (corpus refresh)** — Portal's export already targets OSCAL 1.2.3 (`oscal_export.py:12`), so the new content drops in without a format change; refresh the compliance corpus's control text to the 10-22 catalog (the fetched yaml header confirms version 5.2.0 / oscal-version 1.2.3 / last-modified 2026-10-22) |
| **NERC CIP-010-6 / CIP-013-4 drafts** (Project 2025-06, supply-chain risk management) | posted 2026-11-20, comments close 2026-12-21 | Draft 2 open for comment; also Project 2024-02 (Energy Assurance 001-1) ballots Dec 1–10; **CIP-002-8…CIP-015-2 enforcement dates land 2028–2029** | **status change — record** — first sweep found "no NERC implementation-plan date that would close T3-COMPLIANCE-REG-001"; the 2028-2029 effective-date table (CIP-002-8 July 2028, CIP-015-2 Oct 2029) is that dated material, published in the window. File: the compliance register entry (`T3-COMPLIANCE-REG-001`) |
| **compliance-trestle v5.2.2** | 2026-12-08 | bug fixes incl. security-flavoured: disallow external file references from OSCAL docs by default, confine model output paths | **inert** — Portal does not depend on trestle (no pin in `pyproject.toml`); its own `oscal_export.py` covers the export path |
| NIST 800-53 | 5.2.0 published 2025-08-27 (outside window); OSCAL artifact refreshed 10-22 (in window) | no new revision | **checked — content refresh only** |
| CSF 2.0 profiles | refreshed within oscal-content 1.6.0 | no standalone profile release surfaced | **checked** |

Coverage row (Compliance): incumbent OSCAL 1.2.3 export (`portal/modules/compliance/core/oscal_export.py:12`) + 800-53 corpus · sources: oscal-content releases, NIST catalog yaml, trestle, NERC weekly updates, OLIR mapping · items in window: OSCAL Content 1.6.0, NERC CIP drafts + 2028-29 effective dates, trestle 5.2.2 · verdicts above.

### Area 13 — Data / CAD / OCR-adjacent (incumbent: DuckDB + CadQuery/build123d)

Incumbents (file:line): `import duckdb` in the data MCP (`portal/modules/data/tools/`);
`from build123d` + CadQuery in the CAD module (`portal/modules/cad/tools/`), CAD MCP :8926.

Sources checked: [DuckDB 2.0.1 LTS announcement 11-20](https://duckdb.org/2026/11/20/announcing-duckdb-201.html), [duckdb/duckdb releases (2.0.0 Cyanoptera, 10-21)](https://github.com/duckdb/duckdb/releases), [earthtojake/text-to-cad releases (v0.10.2 11-03 → v0.11.17 11-23)](https://github.com/earthtojake/text-to-cad/releases), [dudarik text-to-cad workflow 11-05](https://dudarik.com/en/blog/text-to-cad/).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **DuckDB 2.0.0 LTS "Cyanoptera" + 2.0.1** | 10-21 / 11-20 | new LTS line (supported to ≥Oct 2027); **1.4 LTS EOL 2026-11-17**; 2.0.1 security fixes: SECRET scope-matching tightening + remote path traversal fix (#28684, in the `enable_external_access=false` config), MADV_FREE silent-corruption avoidance, Brotli CVE; behaviour change: `UPDATE ... FROM`/`MERGE` again apply every match; Sirius GPU extension is NVIDIA-only | **adopt** — if any environment is on 1.4 it passed EOL on Nov 17 with known CVEs fixed in 2.0.1; the traversal fix matters for a server that reads user files. File: the duckdb pin in `pyproject.toml` + the data MCP |
| **earthtojake/text-to-cad v0.10.x→v0.11.x** | 11-03→11-23 | agent-skills harness for build123d: model-as-Python-script, incremental `.xbf` rebuilds, DFM checks, engineering drawings, local viewer; works with agent CLIs | **trial (low)** — same geometry kernel Portal already uses (build123d/Open CASCADE); the skills/DFM/drawing layer is the delta. File: `portal/modules/cad/tools/` could borrow the skill prompts without the harness |
| CadQuery / build123d core | no release page fetched this pass | — | **checked (indirect)** |

Coverage row (Data/CAD): incumbent duckdb (data MCP) + CadQuery/build123d (CAD MCP :8926) · sources: DuckDB announcements/releases, text-to-cad releases, dudarik · items in window: DuckDB 2.0.0/2.0.1 LTS, text-to-cad v0.10-0.11 · verdicts above.

### Area 14 — Pipeline / engines / Open WebUI / MCP

Incumbents (file:line): oMLX :8085 and Ollama :11434 behind `config/backends.yaml`; weekly
stable-only updater (`scripts/engine_autoupdate.py:1-39`, rc exclusion `scripts/check_updates.py`
`_release_gap` 241-249); `mlx-lm>=0.31.3`, `mlx>=0.32.2`, `mlx-vlm>=0.6.17` (`pyproject.toml:144-151`);
Open WebUI pin `v0.14.0` (`deploy/portal-5/Dockerfile.openwebui:7`); MFLUX needs `mlx >=0.32.0,<0.33.0`
(PyPI). The first sweep (window 12-06→12-10) already covers oMLX 0.8.5/0.8.6rc1, Ollama 0.40.21/0.40.22-rc1,
Splash 1.7.6→1.8.0, Open WebUI 0.14.0, llama.cpp b12973→b13132, mlx-lm Qwen4 PRs — not repeated here.

Sources checked: [ollamaherd oMLX-vs-Ollama guide (read 11-24)](https://ollamaherd.com/guides/omlx-vs-ollama), [Ollama releases v0.40.12→v0.40.20](https://github.com/Ollama/ollama/releases), [unifiedmem oMLX 0.7 / Ollama 0.40 note 10-14](https://unifiedmem.dev/blog/omlx-07-ollama-mlx-default/), [llmcheck Muse Spark Open runtime matrix (updated 12-07)](https://llmcheck.net/blog/muse-spark-open-mac/), [llm-releases changelog](https://www.llm-releases.com/changelog), MCP cadence via the first sweep (release-cadence post 11-10).

Items found in window (90-day view the first sweep's 5-day window missed):

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **oMLX 0.7.0→0.8.0 line** | 09-30→11-18 | 0.7.0 rebuilt the memory guard into `safe`/`balanced`/`aggressive` tiers (the knobs CLAUDE.md rule 15 propagates); 0.7.1+ serves GGUF through the external Splash engine; 0.7.x added partial-block KV reuse; 0.8.0 stable 11-18 | **keep** — host already on 0.8.5 (OMLX_085_SEAT_REREAD_20261206); the updater owns the rest. Status confirmed, not re-ranked |
| **Ollama 0.40.0 MLX-by-default on Apple Silicon** | 2026-09-25 | Mac default runner flipped to MLX for supported architectures; 0.40.17+ serves 1–8 concurrent requests | **keep** — contract check already gates upgrades; the concurrency change alters nothing in `config/backends.yaml` but is context for load-guard math |
| **mlx-vlm 0.8.0** (Neywa-Labs) | 2026-11-16 | current VLM line (0.7.10 10-21 first with image+video+audio input); Portal floor is `>=0.6.17` ("tracks the installed runtime", `pyproject.toml:147`) | **trial** — the floor is three minor lines behind; qwen3_vl fixes ride these releases (the floor comment exists for exactly that). Cost: a runtime bump behind the :8942 reranker + live rerank re-read |
| **MCP spec cadence: next release March 2027** | cadence post 2026-11-10 | no spec change in window | **checked — nothing to do** (first sweep conclusion re-confirmed) |
| Open WebUI 0.13.3→0.14.0 | 11-08→12-07 | pin already at 0.14.0 | **checked — pin current** |
| llama.cpp b11671→b13132 daily line | window | Homebrew formula lag bit a user on 10-28 (llmcheck); Portal does not consume llama.cpp directly | **checked — inert** |
| Splash 1.7.x→1.8.0 | 12-04→12-09 | covered by first sweep | **keep — not a backend type here** |

Coverage row (Pipeline/engines): incumbent oMLX :8085 + Ollama :11434 (stable-only weekly updater) + mlx-lm/mlx/mlx-vlm pins · sources: ollamaherd, Ollama releases, unifiedmem, llmcheck, llm-releases · items in window: oMLX 0.7→0.8.0, Ollama 0.40.0 MLX-default + 0.40.12-20, mlx-vlm 0.8.0, MCP cadence · verdicts above (12-06→12-10 engine items live in `docs/research/LANDSCAPE_20261210.md`, not duplicated).

### Area 15 — Models (general / reasoning / vision ≤ 64 GB)

Incumbent seats (file:line): the seated roster in `config/backends.yaml` — Qwen3.8-27B (coding,
`config/backends.yaml:32`), Qwen3.6-35B-A3B (`:37`), LFM2.5-24B-A2B (`:48`), Nemotron-3.5-Lightning-30B
(`:56`), gemma4-26b (`:64`), granite4.1 30b/8b (`:90,134`), `inkling-2-mini:ctx256k` (`:100`),
Qwen4-35B-A3B-oQ4e-mtp (hunt, `:927` region), Magistral-Small (`:156`), plus intent classifier
default `gemma-4-E4B-it-OBLITERATED-GGUF` (CLAUDE.md rule 6).

Sources checked: [aiadoption release record](https://aiadoption.org/record/open-weight-model-releases/), [gpuwerk autumn-2026 21-release audit (HF-checked 11-07)](https://gpuwerk.com/blog/open-weight-llm-releases-autumn-2026/), [PacketNebula weights/licence tracker (verified 10-17)](https://packetnebula.com/trackers/open-weight-models/), [computingforgeeks comparison (updated 12-10)](https://computingforgeeks.com/open-source-llm-comparison/), [GPUJournal model index](https://gpujournal.ai/models), [HF Qwen4 launch post 12-04](https://huggingface.co/blog/qwen4), [llm-releases changelog](https://www.llm-releases.com/changelog), plus the Ollama release notes from Area 14.

Items found in window (only items not already decided in `LANDSCAPE_20261205.md` / `LANDSCAPE_20261210.md`):

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **Nemotron 3.5 Bolt E4B** (8B/4B-effective, OpenMDW-1.1) | 2026-10-23 | post-trained **from Gemma-4-E4B-it** — the same base as Portal's Layer-1 intent classifier — 64K ctx, ~4 GB, "for local conversational agents" | **trial (low)** — a drop-in-shaped challenger for the router classifier seat; needs the standard live intent A/B before any seat moves. Files: router classifier default (CLAUDE.md rule 6) + `config/backends.yaml` |
| **Granite 4.1 LLMON preview 3B/8B** (Apache 2.0) | 2026-11-12 | instruct models trained on LLMON markup that **separates instructions from untrusted data to resist prompt injection** | **trial** — a model-side defence that pairs with Portal's injection-filter work (I1 lanes); cost is a host install + an injection-probe A/B against the current guard. Preview-grade weights are the caveat |
| **Granite Switch 4.1 8B/30B** (Apache 2.0) | 2026-10-14/15 | dense checkpoints bundling **decision and guardian-core adapters** + English speech in one repo; 30B BF16 59.99 GB (tight), Q4 ≈17 GB; card pins vLLM <0.31 (gap) | **trial (low)** — the decision/guardian adapters are the same idea as AutoTrust below; quality on the card's own benchmarks is not published |
| **AutoTrust decision models (9b / 35b / 27b-vl)** | in Ollama 0.40.15, 2026-11-03 | a new model **class**: read text, return choices, yes/no probabilities and ratings; Apple-silicon supported | **trial** — a calibrated-probability engine for the router/council verdicts Portal currently asks an LLM to freehand. Files: `config/backends.yaml` + the orchestration/council prompt paths |
| **Molmo 3** (Ai2, 4B/8B VLM) | 2026-11-28 | multi-image, 3D/spatial understanding, **pointing and segmentation**, day-0 Apple-silicon support | **trial (low)** — pointing/segmentation is a vision capability the Qwen3-VL reranker seat does not offer; would power a new visual-grounding tool on `:8942`'s pattern |
| **MiMo V2.6** (Xiaomi, 9B, code/agent) | 2026-11-03 | small agentic coder | **trial (low)** — far below the seated Qwen3.8-27B on any evidence fetched; screen only as an edge/light-seat candidate |
| **Nanbeige4.3-33B** (Apache 2.0, dense) | 2026-10-24 | Q4 20.8 GB, 512K ctx | **trial (low)** — no benchmark row fetched; screen-or-skip |
| **LFM3** (Liquid, 1.7B … LFM3-audio/omni) | in window (LFM3 on Linux/Windows 11-03; LFM3 TTS in Ollama 0.40.13) | successor to the seated LFM2.5 family | **needs an A/B** — LFM2.5-24B-A2B is seated (`config/backends.yaml:48`); LFM3-24B-class weights were not confirmed in fetched sources, so this is a watch item, not a swap |
| **Qwen4-35B-A3B multimodal inputs** | 2026-12-04 (weights; first open Qwen4) | the seated hunt checkpoint is natively multimodal (text/image/video, 1M ctx, Apache 2.0) | **keep + note** — the seat is already registered; its image/video input is an unused capability worth one live probe before claiming |
| Nemotron 3.5 Bolt 74B-A9B | 2026-10-15 | 2-bit "24 GB" build 24.1 GB, Q4_K_XL 50.2 GB fits 64 GB; card's own PinchBench shows **Qwen3.6-35B-A3B ahead** (88.07 vs 87.82) | **ignore — worse than incumbent on the card's own evidence** |
| Nemotron 3.5 Super VL 120B-A12B | 2026-10-15 | NVFP4 75.0 GB | **ignore — cannot run on a 64 GB Mac at all** (BF16 248.9 GB) |
| Kimi K3.1 Pro (11-02/04), MiniMax-M3.1-Flash (10-23), Mistral Large 4 (10-29), Muse Spark Open 816B (10-15), Atria Dawn (10-23) | window | 428B–2.8T class | **ignore — cannot run on a 64 GB Mac at all** (K3.1 Pro licence is also custom) |
| **GLM-5.4** | 2026-11-23 | Loop Transformer flagship; **weights not released** (promised after safety hardening) | **ignore — no local weights yet** |
| **Qwen4-Max** | 2026-11-16 | 2.4T proprietary API | **ignore — cloud-only** |
| Inkling 2 Small | announced 2026-11-05 | closed weights | **ignore — no local weights** (Inkling 2 *Mini* stays seated) |
| Ripple-65B-Preview (11-04), Arete-27B (11-06) | window | already tracked | **status unchanged** — `TRIAL_RIPPLE65B_MEMORY_FIRST_20261206.md` (memory gate pending); Arete "not a capability challenger" per 12-05 note |
| MedGemma 2 (11-28), LFM3-audio/omni TTS | window | health VLM; Liquid audio TTS | **trial (low), no current consumer** — MedGemma has no Portal module behind it; LFM3 audio overlaps the mlx-audio seat (Area 4) |
| Phi / OLMo / Cohere / LongCat-2.5 | no in-window open release surfaced in fetched sources | Phi-4 line unchanged since Mar 2026; LongCat-2.5 has no HF repo (gpuwerk) | **checked — nothing surfaced** |

Coverage row (Models): incumbent seated roster (`config/backends.yaml`) · sources: aiadoption, gpuwerk autumn audit, PacketNebula, computingforgeeks, GPUJournal, HF Qwen4 post, llm-releases, Ollama notes · items in window: Bolt E4B/Super VL, Granite LLMON + Switch, AutoTrust, Molmo 3, MiMo V2.6, Nanbeige4.3, LFM3 line, Qwen4-35B-A3B, GLM-5.4, Qwen4-Max, frontier-oversize batch · verdicts above.

### Area 16 — Coding / agents / orchestration

Incumbents (file:line): `auto-coding` workspace seated on `Qwen3.8-27B-oQ4e-mtp` with an exposed
`:opencode` profile (`config/backends.yaml:880-888`); opencode is the harness the pending
Inkling-adapter trial targets (`docs/research/LANDSCAPE_20261210.md` item 4); Pi/Hermes adapters on
the 2026-12-05 list. No coding agent is a Portal dependency; the seats meet the harnesses through
profiles.

Sources checked: [TerminalBlog harness changelog archive (150 releases / 13 agents, fetched 12-08)](https://terminalblog.com/changelog/archive/), [AgentVera agent changelog table](https://agentvera.dev/en/agent-changelog/), [RepoJournal November review 11-30](https://repojournal.com/showcase/ai-agents/month/2026-11-01/claude-code-ships-code-mode-opencode-breaks-v2-protocol), [Code×Radar November changes](https://codexradar.dev/changes/2026/11/), [AGXmart 11-14 weekly](https://agxmart.com/blog/ai-coding-agent-news-november-2026), [beevr terminal-agents table 11-24](https://beevr.ai/blog/terminal-ai-coding-agents).

Items found in window:

| Item | Date | What | Verdict |
| --- | --- | --- | --- |
| **OpenCode v2 protocol line (2.3.0→2.4.3)** | 11-13→11-29 | daemon-protocol break (11-05) and v2 breaking changes; 2.3.0 subagents-in-background-by-default; 2.4.0 built-in browser + automations + **video generation**; 2.4.3 asks before `opencode://` links and **per-version approval for MCP-loaded skills** | **status change — verify** — the seated `:opencode` profile and the pending Inkling-OpenCode adapter were written against a pre-v2 harness; before that trial runs, pin/record the host opencode version (the adapter's "trained for a build the operator is not running" failure mode is now concrete). File: `config/backends.yaml:880-888` comment + host opencode install |
| Codex CLI 0.167→0.172 (rust) | 11-06→11-24 | `codex exec` keeps project MCP servers off in untrusted dirs (0.169); Code Mode gRPC (0.172); realtime voice | **checked — not a Portal dependency** (weekly updater may install the CLI) |
| Goose 1.58→1.61.1 | 11-09→11-26 | **session-import RCE patch** and MCP-header-as-secret hardening (1.61.x) | **checked — not integrated**; the RCE class is context for any harness that imports foreign sessions |
| Cline 4.1.27/4.1.28 + cli 3.0.75 | 11-21→11-26 | fixed a file-read cutoff that hid file middles; one-shot runs default to yolo; stops reading `.env` | **checked — not integrated** |
| OpenHands 1.35→1.47 | 11-03→11-29 | ~13 releases; closed a loopback rebinding hole (11-27) | **checked — not integrated** |
| Aider 0.86.2 | 2026-02-12, stalled | no release in window | **checked — nothing new** |
| Claude Code 2.1.32x Code Mode | 11-13→11-23 | Code Mode + plugin version gating | **checked — context only** (the orchestration module's own tool loop is Portal-owned) |
| pi | not surfaced in fetched sources | — | **checked — nothing surfaced** |

Coverage row (Coding/agents/orchestration): incumbent opencode harness + seated Qwen3.8 `:opencode` profile · sources: TerminalBlog archive, AgentVera, RepoJournal, Code×Radar, AGXmart, beevr · items in window: OpenCode v2 line, Codex/Goose/Cline/OpenHands cadence · verdicts above.

## Ranked shortlist (Step 4)

Every found item is adopt / trial / ignore / inert with its reason, URL and the file it would
change — or "inert" (no Portal consumer). The four ignore criteria: worse than incumbent on
evidence; cannot run on a 64 GB arm64 Mac at all; cloud-only/no local weights; licence forbids
personal local use. Requiring a different engine/runtime is **trial cost**, never an ignore reason.

**Adopt** (verify live, no experiment needed):

- MFLUX 0.24.0 host — Pillow-13 CVE fix (GHSA-5x8w-8jj5-q52h), `--small-text-encoder` for qwen-2.1 (2.1 GB vs 17.5 GB), bf16 row-strip VAE decode (~1.6 GB vs 7-14 GB) — [releases](https://github.com/mflux-community/mflux/releases/tag/v.0.24.0). File: host install; optional flag wiring in `portal/modules/media/tools/mflux_mcp.py`.
- DuckDB 2.0.1 LTS — 1.4 EOL 2026-11-17; SECRET-scope traversal fix; [announcement](https://duckdb.org/2026/11/20/announcing-duckdb-201.html). File: `pyproject.toml` duckdb pin.
- ATT&CK v20.1 ICS/Enterprise data refresh — [updates page](https://attack.mitre.org/resources/updates/). File: `scripts/refresh_mitre_ics_catalog.py` → `portal/modules/security/core/siem/mitre_ics_techniques.json`.
- ltx-2-mlx ≥0.18.0 host — DFR ~2× faster at 1536×1024, guide bindings — [releases](https://github.com/dgrauet/ltx-2-mlx/releases). File: host install.
- mlx-audio current (0.6.10) — Kokoro/normalizer/perf fixes — [releases](https://github.com/Neywa-Labs/mlx-audio/releases). File: host install; `pyproject.toml:157` floor.
- RE tools current: Ghidra 12.1.4, radare2 6.2.4, angr 10.0.3 — [versions table](https://aiengineeringfromscratch.com/learn/tools-and-protocols/the-reverse-engineering-landscape). File: host installs.
- OSCAL Content 1.6.0 corpus refresh (800-53 5.2.0 / CSF v2 / 800-172 rev3, OSCAL 1.2.3) — [release](https://github.com/usnistgov/oscal-content/releases). File: compliance corpus ingest; export format unchanged (`oscal_export.py:12`).

**Trial** (ranked; items 1-10 in Top trials above):

11. Nemotron 3.5 Transcribe — see trial 3. Files: `:8924` host job.
12. OpenCode v2 profile verification (pre-work for the Inkling adapter trial) — [Code×Radar](https://codexradar.dev/changes/2026/11/). File: `config/backends.yaml:880-888` comment.
13. Cognee v1.6.11 recall screen vs :8920 — [releases](https://github.com/topoteretes/cognee/releases). Cost: parallel install on the same LanceDB store.
14. Molmo 3 grounding tool — [Ollama 0.40.20 notes](https://github.com/Ollama/ollama/releases/tag/v0.40.20). File: a sibling of `scripts/vl-retrieval-server.py`.
15. Granite 4.1 LLMON preview vs the I1 injection filter — [llm-releases](https://www.llm-releases.com/changelog). Files: `config/backends.yaml` + injection-probe harness.
16. SANA-Video 2.5 screen vs LTX-2.5 q4 — [NVlabs/Sana](https://github.com/NVlabs/Sana). Cost: new runtime.
17. SearXNG-native MCPs: searxNcrawl — [site](https://www.searxncrawl.io/); GPT Researcher 3.8.0 with SearXNG retriever — [k3llar](https://k3llar.com/writing/2026-11-09-harnesses-open-self-hosted.html).
18. Fibo 2.0 / MOSS-Image / Krea 2 mflux-native screens vs `flux3-klein` — [MFLUX 0.24.0](https://github.com/mflux-community/mflux/releases/tag/v.0.24.0). Cost: one command each; AA open-board ranks are the prior (Fibo 1035, others unranked).
19. Nemotron 3.5 Bolt E4B router-classifier A/B — [llm-releases](https://www.llm-releases.com/changelog). Files: classifier default + `config/backends.yaml`.
20. harrier-oss-v1-0.6b embedder A/B — [gpuwerk MTEB](https://gpuwerk.com/blog/best-open-embedding-models/). File: `:8946` model config.
    Resolved 2026-12-20: keep `google/embeddinggemma-2` on `:8946`. Do not trial and do not repoint the seat. Evidence is the "Item 20 outcome" section at the end of this file. The title of this entry is unchanged so the backlog key stays put.

**Ignore** (criterion named):

- Cloud-only / no local weights: FLUX 3.1 Image + FLUX 3.1 Video ([BFL notes](https://docs.bfl.ml/release-notes)), Nano Banana 3, GPT Image 2.6, Kling Image 4.0, Seedream 5.5, MAI-Image-2.7, Hy-Image-3.5, HappyWan/Wan ≥2.5 ([TNW](https://thenextweb.com/news/alibaba-happywan-wan-4-45-second-ai-video-fal)), Stable Audio Nov notes, Qwen4-Max, GLM-5.4 (no weights yet), Inkling 2 Small (closed), Voxtral 3 (weights unconfirmed), Zep hosted.
- Cannot run on a 64 GB Mac: Kimi K3.1 Pro, MiniMax-M3.1-Flash, Mistral Large 4, Muse Spark Open, Atria Dawn, Nemotron 3.5 Super VL (NVFP4 75 GB), GLM-5.x (372 GB+ compressed), HunyuanImage 3.0 (multi-GPU).
- Worse than incumbent on evidence: HiDream-O1-Image (979 vs Klein 1038 arena), ERNIE/GLM/LongCat image (913/884/861), Nemotron 3.5 Bolt 74B (its own card shows Qwen3.6 ahead, [PacketNebula](https://packetnebula.com/trackers/open-weight-models/)), MusicGen (NC + no app support), F5-TTS (NC + below Higgs/Qwen3-TTS), Sana-Sprint (no arena row, quality tier below incumbent), jina v5 (NC + self-reported), mlx-gen (same models as incumbent MFLUX).
- Licence forbids the use: none new — Qwen-Image-2.1's switch to Qwen Research License and Fibo 2.0's CC-BY-NC still permit personal local use; recorded as constraints, not blockers.

**Inert** (recorded, no consumer): FLUX 3 Klein Base (no LoRA training here), CTI-REALM study (design evidence), trestle 5.2.2 (unused dep), Firecrawl SearXNG backend (context), cve.bz aggregator, Parakeet-realtime EOU (no live voice loop), DeerFlow 2 (crowded-field also-ran), Magenta RealTime 2 / MedGemma 2 / LFM3-audio (no module behind them yet — promoted to trial if the operator wants the capability).

## New module candidates (operator addendum 2)

Ranked; each with integration shape, licence, local fit, and a one-line suggested trial.

1. **Deep-research engine (Local Deep Research v2.0)** — what: plan→search→reflect→cite loop with an MCP server and egress scopes. Why: :8922 today is single-loop; LDR reports ~95% SimpleQA with local models. Shape: MCP server beside `portal-research` (:8922) reusing SearXNG :8088. Licence MIT; local-first; [release](https://github.com/LearningCircuit/local-deep-research/releases/tag/v2.0.0). Trial: one brief through LDR vs the incumbent loop, grade citations.
2. **Visual-grounding tool (Molmo 3)** — what: pointing/segmentation + multi-image/3D VLM, 4B/8B, day-0 Apple silicon. Why: the Qwen3-VL seat reranks but cannot point. Shape: host job on the :8942 pattern (`scripts/vl-retrieval-server.py`). Licence Apache-2.0 (Ai2); [Ollama 0.40.20](https://github.com/Ollama/ollama/releases/tag/v0.40.20). Trial: grounding accuracy on real workspace screenshots vs prompt-only VLM.
3. **Calibrated decision head (AutoTrust 9b/35b/27b-vl)** — what: returns choices/probabilities/ratings instead of prose. Why: Layer-1 routing and council verdicts currently freehand an LLM. Shape: pipeline feature + `config/backends.yaml` entry. Licence per provider (verify); Apple silicon per Ollama 0.40.15. Trial: route 1k real intents, compare accuracy/calibration vs the classifier.
4. **Video-to-audio foley (HunyuanVideo-Foley XXL via mlx-audio 0.6.9)** — what: generate synchronized sound for silent clips. Why: the video module generates audio+video from LTX but cannot add foley to existing video. Shape: new tool on the media family (:8935/:8912). mlx-audio-native; licence = Hunyuan community terms (verify territorial clause). Trial: foley one silent clip, operator blind listen.
5. **Search+crawl MCP (searxNcrawl)** — what: SearXNG search + Crawl4AI markdown crawl + authenticated crawls over MCP. Why: composes the two incumbents Portal already runs. Shape: uvx-launched MCP beside browser/research. MIT; [site](https://www.searxncrawl.io/). Trial: crawl 20 docs pages, compare markdown cleanliness vs the browser MCP.
6. **Injection-resistant instruct seat (Granite 4.1 LLMON 3B/8B)** — what: models trained to separate instructions from untrusted data. Why: model-side defence for the I1 injection-filter work. Shape: `config/backends.yaml` entry + probe harness. Apache 2.0; preview-grade. Trial: injection-probe suite vs the current filter.
7. **CAD skills layer (earthtojake/text-to-cad)** — what: build123d skill prompts, DFM checks, drawing generation, incremental rebuild. Why: the CAD MCP has the same kernel without the agent-skills layer. Shape: borrow skill prompts into `portal/modules/cad/tools/`. Licence per repo (verify); local. Trial: one DFM-checked part through the borrowed skills.
8. **Graph memory alternative (Cognee)** — what: document→graph+vector memory on LanceDB with local extraction. Why: same store as :8920, so an A/B is cheap. Shape: side-by-side store, compare recall. Apache 2.0; [releases](https://github.com/topoteretes/cognee/releases). Trial: 100-question recall A/B on the real corpus.

## What the first sweep missed (Step 5)

Items inside the first sweep's 5-day window (12-06→12-10) that its sources should have caught, and
the fix each one implies for the daily brief:

1. **mlx-audio v0.6.10 (12-07)** — a speech-runtime release inside its own window, missed because the
   sweep's "Image, video, music, speech" line checked only model releases (ACE-Step, Parakeet), not
   the *runtime* release feeds. Fix: the daily brief must list each incumbent dependency's GitHub
   releases feed, not just model pages.
2. **pySigma v2.3.0 (12-03) — and v2.4.0 (12-05, one day before its window opened)** — missed because
   the security line looked only for new weights (Foundation-Sec) and Sec-ACE, not the Sigma toolchain.
   Same fix as (1).
3. **Research/browser had no source list at all** — the sweep's structure had no row for it; LDR
   2.0.5 (11-28), searxNcrawl and the Firecrawl SearXNG backend (11-02) were all invisible to it.
   Fix: the per-area source minimums this pass used (they are written into the coverage table).
4. **The Ideogram miss itself** (4.6 Dev released 12-09, inside its window) — no vendor release page
   in its checklist. Fix: media-family vendor blogs belong in the brief's named sources. (Ideogram
   itself is this pass's separate lane.)
5. **Status changes were invisible to it**: Chatterbox retirement notice (11-04), DuckDB 1.4 LTS EOL
   (11-17), ACE-Step weights licence confirmation (11-09), Qwen-Image-2.1's licence switch to
   non-commercial — none is a "new release", and all four change operations or obligations. Fix: the
   daily brief should ask for *retirements, EOLs and licence changes* per incumbent, not only additions.
6. **Leaderboard movers were not a source**: AA's image board added 13 models in 30 days and RTEB's
   #1 changed hands in November; the sweep cited no board. Fix: name the boards (AA image, MTEB/RTEB,
   Open ASR, OmniDocBench) in the daily brief and record rank deltas, not just launches.

## Sources not used as proof

- Vendor speed/quality claims (BFL "3-second generation", MiroMind BrowseComp, ACE-Step "under 2s",
  LDR "~95% SimpleQA", Qwen3-TTS "97 ms") are quoted as publisher numbers on publisher hardware and
  none was run here.
- Community roundups (ModelFit-class sites, YouTube) were not used for any number; where one was
  opened it only pointed at a primary page.
- Leaderboard rows (AA, MTEB/RTEB, Open ASR, OmniDocBench) are read-as-of dates (11-05→12-10 as
  marked per row); ranks move and self-reported rows are marked "self" where the source marked them.
- gpuwerk's autumn-2026 model audit and PacketNebula were used for repo-checked facts (weights
  public, sizes, licences as they read them); their benchmark omissions are preserved, not filled.
- No weights were downloaded, no model was run, and no Portal service was touched: every verdict
  above is a desk judgement from the cited pages, and the live instrument stays the operator's.

## Item 20 outcome (2026-12-20)

Resolution of shortlist item 20. The 2026-12-10 lines above stay as the proposal. This section replaces "trial (low) — the 0.6b as an A/B challenger on the same seat." Nothing was installed or downloaded. No seat, route, or model file was edited. Vendor and blog numbers are publisher or third-party figures, not Portal results.

**Verdict: keep `google/embeddinggemma-2` on `:8946`. Do not trial. Do not repoint the seat.**

The four ignore criteria at the top of this note do not fire. The 0.6B has local MIT weights and fits a 64 GB Mac. Closing the item is not a cost-based ignore. The same-seat A/B is the wrong instrument, and the weights are the retired predecessor, not an in-window release.

The shortlist's reason is the [gpuwerk MTEB table](https://gpuwerk.com/blog/best-open-embedding-models/) (Samuel Seidel, published and sources-checked 2026-11-07). That article averages `embeddings-benchmark/results` (push dated 2026-11-05 there) over mteb 2.27.1 task lists: harrier-oss-v1-0.6b multilingual 69.01 / English 70.64, Qwen3-Embedding-0.6B 64.34 / 70.47, embeddinggemma-2 60.52 (card 61.36) / 67.53 (card 68.46). The same page's per-language retrieval slice does not put the 0.6B ahead of EmbeddingGemma 2 on the Wikipedia tasks it printed (nDCG@10): Wikipedia cs 84.0 vs 90.4, Wikipedia de 87.5 vs 90.4, Belebele pl 90.2 vs 92.0, Belebele cs 90.7 vs 92.2. MIRACL hard-negatives de/fr go the other way (56.4 vs 55.2, 57.9 vs 54.6). gpuwerk also says Harrier metadata lists 27 of 131 MMTEB task names in its training data. That count was not re-opened in the results repo for this section. The Microsoft card's own multilingual figure is 69.0, not 69.01.

Those means are not a Portal recall number. `docs/MODEL_SEAT_PROCESS.md` rule 9 keeps an unproven incumbent. Rule 1: a run exists only for a named seat decision.

The seat the line would move is not a swappable text encoder. `POST /v1/embeddings` forwards to `platform_embedder` and applies no prefixes (`portal/platform/inference/router/embeddings.py:1-6,31-32`). The only accepted model is `google/embeddinggemma-2` (`config/backends.yaml:1381-1396`). Optional `dimensions` must be one of `(768, 512, 256, 128)` (`portal/platform/inference/router/embeddings.py:167-173`; `portal/platform/embedding/contract.py:24-27`). The load guard treats that name as a non-evictable resident tag (`portal/platform/inference/load_guard.py:286-298`). The host job is `com.portal5.eg2-embedding` on port 8946 (`config/portal.yaml:702-705`). The server is text, image, audio, and video in one 768-d space, bfloat16 or float32 (`scripts/eg2-embedding-server.py:1-30,65-76`). Prefixes are the EmbeddingGemma 2 card strings (`portal/platform/embedding/contract.py:1-13,73-84`). Stored vectors are stamped `model@revision:dim` (`portal/platform/embedding/contract.py:127-143`). Fusion τ=0.88 was measured for EmbeddingGemma 2 (`portal/platform/retrieval/fusion.py:27-33`). `embedding_candidates` has no Harrier id (`config/backends.yaml:1398-1410`).

Hugging Face API `microsoft/harrier-oss-v1-0.6b`, read 2026-12-20: `createdAt` and `lastModified` both `2026-03-30T08:00:59.000Z`, sha `f9b9dc8d367d443f2479d27aa5d8d2850c0774ee`, license mit, ungated, `pipeline_tag` feature-extraction, `library_name` sentence-transformers, architecture `Qwen3Model`, safetensors BF16 596,049,920 parameters, file size 1,192,133,232 bytes. Tags are text languages. The card README says text embeddings, last-token pooling, L2 normalization, 1,024 dimensions, 32,768 tokens, and that queries need `Instruct:` / `Query:` (or `web_search_query`, `sts_query`, `bitext_query`). The Transformers snippet calls `model.cuda()`. The release is before this sweep's window (2026-09-11 → 2026-12-10). The November blog restates March weights.

This repo already retired that model. CHANGELOG 7.1.0 (2026-05-28) recorded incumbent Harrier as competitive on the wider MTEB v2 field (`CHANGELOG.md:464-465`). `reports/embedding_consumers/PHASE0_LIVE_TRUTH.md:6` (2026-10-07): the Harrier server was not serving; `:8917` was MLX Qwen3-Embedding-0.6B. `reports/embedding_consumers/EG2_CUTOVER.md` (2026-10-08) moved memory, Open WebUI RAG, and RAG/compliance retrieval to EmbeddingGemma 2 on paired runs and retired `:8917`. On blind `bully_projection` V3, EG2 was not worse than Qwen3-Embedding-0.6B (53 vs 68 discordant, p=0.20). The shortlist's reason is that Harrier beats that same Qwen3-0.6B on a multilingual mean. `docs/WFE_LANDSCAPE_BULLY_20261018.md:11,37,108` (2026-10-18) says keep EmbeddingGemma 2, do not cut over, do not repoint `:8946`, and names Harrier-0.6B as the retired `:8917` default. B1.4 compared distance bands with old Harrier constants (`portal/modules/security/core/bully/embedding_spaces.py:1-42`), which is not a recall bake-off. `KNOWN_LIMITATIONS.md` `P5-FUT-EMBED-001` is obsolete (`KNOWN_LIMITATIONS.md:946`).

A `:8946` swap would have to serve 1,024-d text vectors with a different prefix through a route that rejects any other dimension, stamps identity into every stored table, and also embeds images, audio, and video. The 27B checkpoint (card: 5,376 dimensions, MTEB v2 74.3; gpuwerk: 74.27 and about 54 GB BF16) is a different model and is not item 20. [MTEB issue 4871](https://github.com/embeddings-benchmark/mteb/issues/4871) was still open on 2026-12-20: an independent RTEB(deu/fra) request, with a 2026-07-13 note that the 27B loader was broken under Sentence Transformers v5.4. It is not a Portal result for the 0.6B.

What would reopen it: a named miss on a real Portal corpus, then a shadow index that does not share Lance tables with `:8946`, scored only on that miss. A win would still not be a `:8946` cutover unless dimension, prefixes, modalities, the fusion knee, and the identity stamp are redesigned under their own seat decision. This section does not authorize that run.

Live read from this lane, 2026-12-20, lane HEAD `bad301822`. `GET http://127.0.0.1:8946/health` does not load the model (`scripts/eg2-embedding-server.py:9`):

```text
{"status":"ok","service":"eg2-embedding","model":"google/embeddinggemma-2","modalities":["text","image","audio","video"],"loaded":true,"ready":true}
```

`GET http://127.0.0.1:8946/ready` on that already-loaded process re-ran the canned readiness probe (`scripts/eg2-embedding-server.py:335-362`):

```text
{"ready":true,"identity":{"model":"google/embeddinggemma-2","revision":"914f7f89142e33e77833254d9c9b90c3cef7303b","native_dim":768,"dtype":"bfloat16","device":"mps","backend":"sentence-transformers","modalities":["text","image","audio","video"]},"version_tag":"google/embeddinggemma-2@914f7f89142e:768d","checks":{"native_dim":true,"nan_free":true,"prefix_asymmetry":true,"mrl_renormalized":true},"prefix_asymmetry_cosine":0.965543}
```

`GET http://127.0.0.1:8946/vl/health` returned `embed_model` `google/embeddinggemma-2:768d`, `embedding_dim` 768, reranker upstream `http://localhost:8942`.

Sources for this section: the Microsoft README at `https://huggingface.co/microsoft/harrier-oss-v1-0.6b/raw/main/README.md`, the Hugging Face model API at `https://huggingface.co/api/models/microsoft/harrier-oss-v1-0.6b`, the gpuwerk article above, MTEB issue 4871, `docs/MODEL_SEAT_PROCESS.md`, `docs/WFE_LANDSCAPE_BULLY_20261018.md`, `reports/embedding_consumers/EG2_CUTOVER.md`, and `reports/embedding_consumers/PHASE0_LIVE_TRUTH.md`. `docs/research/LANDSCAPE_20261218.md:13` still lists this backlog id as pending; that file was not edited.
