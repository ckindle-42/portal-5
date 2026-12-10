# Landscape Second Pass — 2026-12-10 (Coverage-Audited, 90-Day Window)

- **Window:** `2026-09-11` → `2026-12-10` (90 days).
- **Fetched / audited:** `2026-12-10`.
- **Target platform:** Portal 5 v8.0.0 on Apple Silicon arm64 (M4 Pro, 64 GB unified memory), local-only, no cloud inference, quantized weights only (no BF16 pulls).
- **Scope:** Research only. No code/config edits, no weights downloaded, no live stack calls.
- **Verdict lens (Operator Addendum 1 & 2, 2026-12-10):**
  - **adopt** — clear, evidence-backed upgrade or low-risk drop-in.
  - **trial** — promising capability or new way of doing things; state the adoption cost (new runtime, engine swap, redesign) and what a live trial would prove. Never mark `ignore` solely because an item requires a different engine, runtime, library, or design than Portal uses today.
  - **ignore** — permitted ONLY when one of the four criteria holds (named explicitly on every ignore):
    1. `(worse)` Worse than incumbent on evidence.
    2. `(no-64gb-arm64)` Cannot run on a 64 GB arm64 Mac at all.
    3. `(cloud-only)` Cloud-only / no local weights.
    4. `(licence)` Licence forbids personal local use.

---

## Top Trials for Operator Review

Ranked across **upgrades** and **new modules** (10 items). Every item fits a 64 GB arm64 Mac locally with quantized weights and an acceptable personal/local licence.

| Rank | Item (Upgrade / New Module) | Adoption Cost | What a Live Trial Would Prove | Portal Target File(s) |
| --- | --- | --- | --- | --- |
| 1 | **Ideogram 4.6 Dev** (2026-12-09, 9.3B + Qwen3-VL-8B, FP8/NF4/MLX) — *Upgrade* | Low–Medium (wire `mflux-generate-ideogram4` immediately or add MLX/NF4 runner for 4.6 Dev) | Whether Ideogram 4.6 Dev beats `flux3-image-klein` / `qwen-image-2.1-turbo` on typography, layout, and multi-step iterative edits within 64 GB unified memory | `portal/modules/media/tools/mflux_mcp.py`, `_admission.py` |
| 2 | **IBM Granite Docling V2** (2026-11-30, 500M & 2B Apache-2.0 VLM) — *Upgrade* | Low–Medium (replace `tesseract-ocr` in `ocr_mcp.py` + add arm in `extractor_ab`) | Whether single-pass VLM-to-DocLang closes the NERC CIP / dense-PDF table & reading-order extraction gap faster than current Docling + Tesseract | `portal/modules/ocr/tools/ocr_mcp.py`, `Dockerfile.mcp.ocr`, `portal/modules/extractor_ab/harness.py` |
| 3 | **MITRE ATT&CK v20 (2026-10-13) + D3FEND v1.6.0 Snapshot Refresh** — *Adopt / Upgrade* | Low (regenerate local JSON snapshots + add version stamp) | Restores two missing major ATT&CK versions (`TA0112` Defense Impairment, AI-enabled techniques, new ICS C2/exec) for `mitre_mcp` and detection-engineering bites | `portal/modules/security/core/siem/mitre_attack_techniques.json`, `mitre_ics_techniques.json`, `mitre_mcp.py` |
| 4 | **Ghidra 12.2 (2026-10-22) Headless + GhidraMCP** — *New Module / Capability* | Medium (arm64 JDK 25 + Ghidra headless container or opt-in MCP server) | Whether real C/Go 1.26 pseudocode decompilation + xrefs dramatically lifts `binresearch` reverse-engineering accuracy over `radare2`/`rizin` disassembly alone | `Dockerfile.binresearch`, `portal/modules/binary_research/`, `config/portal.yaml` |
| 5 | **CISO Assistant v4.4.0 (2026-12-05) MCP GRC Companion** — *New Module* | Medium (optional Docker profile + MCP endpoint in `mcp_fleet`) | Whether wiring an open-source risk register (EBIOS RM, MCP write tools, remote evidence upload) complements Portal's `compliance` reading/OSCAL pipeline without duplicating it | `deploy/portal-5/docker-compose.yml`, `config/portal.yaml` (`mcp_fleet`) |
| 6 | **YARA-X v1.25.0 (2026-11, Rust + Python `yara-x`)** — *Upgrade* | Low–Medium (add `yara-x` validator/scanner alongside `yara-python>=4.5`) | Compatibility with existing Portal YARA rules + faster, memory-safe compilation and 64-bit helpers in `detection_mcp` and `binresearch` | `portal/modules/detection/tools/detection_mcp.py`, `pyproject.toml:80`, `Dockerfile.binresearch` |
| 7 | **Ai2 Molmo 3 (4B/8B, 2026-12-03, Apache-2.0)** — *Upgrade / New Capability* | Low (Ollama 0.40 Q4 pull + bench workspace entry) | Whether coordinate pointing/grounding improves diagram inspection, UI automation (`browser_mcp`), and chart QA over existing vision seats | `config/backends.yaml`, `config/bench_workspaces.yaml` |
| 8 | **Mistral Voxtral 3 Transcribe (2026-10-20) / NVIDIA Nemotron 3.5 Transcribe (2026-10-28)** — *Upgrade* | Low–Medium (bump `mlx-audio` to `0.6.10` + benchmark on real multi-speaker audio) | Whether single-model ASR + built-in diarization beats `parakeet-tdt-0.6b-v3` + `diar_sortformer_4spk` WER and latency on 64 GB MLX | `pyproject.toml:157`, `scripts/lib/services.sh:873` |
| 9 | **EmbeddingGemma 2 Native Vision/Audio Arms + LanceDB–DuckDB SQL Vector** — *Upgrade / New Capability* | Low–Medium (test EG2 170M vision encoder on figure corpus + LanceDB–DuckDB join) | Whether unified 768-d EG2 handles figure-page retrieval (`T2-RAG-TAU-001`) or audio search without a second model, and whether DuckDB SQL+vector simplifies Hunt R2 / `data_mcp` | `portal/platform/embedding/contract.py`, `portal/platform/retrieval/fusion.py`, `portal/modules/data/tools/data_mcp.py` |
| 10 | **MFLUX SeedVR2 Upscaler + YuE2 3B (2026-09) / ACE-Step 1.5 XL** — *New Capability + Upgrade* | Low for SeedVR2 (already in `~/.local/bin`); Medium for music venv rebuild (`P5-ENGINE-CORE-001`) | Adds missing local image upscaling immediately, and tests YuE2 symbolic score planning + unblocks `mlx-audio` MiniMax fallback in music | `portal/modules/media/tools/mflux_mcp.py`, `music_worker.py`, `scripts/engine_install_plan.py` |

**Quick low-risk `adopt` hygiene items (not full trials):** bump `mlx-audio` floor to `>=0.6.10` (`pyproject.toml:157`), bump `OBSCURA_REF` to `v0.2.8` (`deploy/browser-mcp/Dockerfile:15`), bump `duckdb` to `2.0.1 LTS` (`pyproject.toml:83,138` after checking `.duckdb` format migration), and bump `build123d` to `>=0.13.0` (`pyproject.toml:106`).

---

## Coverage Table (Step 3)

| # | Area | Incumbent (`file:line`) | Sources Checked (URLs) | Items Found in Window | Verdict Summary |
| --- | --- | --- | --- | --- | --- |
| 1 | Image | MFLUX `>=0.24.0` (`flux2-klein-4b`, `flux3-image-klein`, `qwen-image-2.1-turbo`, `z-image-turbo`), `portal/modules/media/tools/mflux_mcp.py:83-109` | [ideogram-ai/Ideogram-4.6-dev](https://huggingface.co/ideogram-ai/Ideogram-4.6-dev), [BFL release notes](https://docs.bfl.ml/release-notes), [Qwen-Image-2.1](https://huggingface.co/Qwen), [mflux-community/mflux](https://github.com/mflux-community/mflux), [HiDream](https://huggingface.co/HiDream-ai), [Artificial Analysis Image Arena](https://artificialanalysis.ai/text-to-image/arena), [VisualInference MLX](https://huggingface.co/VisualInference) | Ideogram 4.6 Dev (2026-12-09), Ideogram 4.0 (Jun 2026, already in `~/.local/bin/mflux-generate-ideogram4`), FLUX 3 Image Klein (2026-10-15, already seated), FLUX 3.1 Image (2026-12-03, API), Qwen-Image-2.1 & Turbo (2026-09-20/10-09, already seated), Hy Image 3.5 Preview (2026-09-22, API), MFLUX additions (`mflux-generate-ming`, `mflux-upscale-seedvr2`, `krea2`, `moss-image`), MiniMax H3-Image | **2 trial** (Ideogram 4.6 Dev, Ideogram 4.0 wiring + SeedVR2 upscaler), **2 already seated**, **3 ignore** (cloud-only / pre-window) |
| 2 | Video | `ltx-2-mlx` `0.18.0` (`dgrauet/ltx-2.5-mlx-q4`) + `mlx-video` (`Wan2.2-TI2V-5B-mlx-q8`), `portal/modules/media/tools/video_mlx_mcp.py:61-92` | [dgrauet/ltx-2-mlx](https://github.com/dgrauet/ltx-2-mlx/releases), [Blaizzy/mlx-video](https://github.com/Blaizzy/mlx-video), [Wan2.2 HF](https://huggingface.co/Wan-AI), [HunyuanVideo](https://huggingface.co/tencent), [BFL release notes](https://docs.bfl.ml/release-notes) | LTX-2.5 MLX (`0.18.0`, 2026-10-22, already seated), HunyuanVideo 1.5 (8.3B), Wan2.5/2.6 (API-first), FLUX 3.1 Video (2026-12-09, API), MiniMax H3 Video | **1 trial** (HunyuanVideo 1.5 8.3B via `mlx-video`/MPS), **1 already seated**, **2 ignore** (cloud-only) |
| 3 | Music / audio gen | ACE-Step (held `mlx==0.30.6`) + blocked MiniMax fallback, `portal/modules/media/tools/music_mcp.py`, `KNOWN_LIMITATIONS.md:79-82` | [ACE-Step GitHub](https://github.com/ace-step/ACE-Step), [YuE2 HF](https://huggingface.co/m-a-p), [MiniMax Music 3 HF](https://huggingface.co/MiniMaxAI), [DiffRhythm](https://github.com/ASLP-lab/DiffRhythm), [Stable Audio Open](https://huggingface.co/stabilityai) | YuE2 3B (2026-09, symbolic score planning, 48 kHz stereo), ACE-Step v1.5 / XL (4B DiT, MIT), MiniMax Music 3 (2026-08, 8B open weights) | **2 trial** (YuE2 3B, ACE-Step 1.5 XL + unblock MiniMax `mlx` hold), **2 ignore** (worse/pre-window) |
| 4 | Speech TTS | `mlx-audio>=0.4.8` (Kokoro, Qwen3-TTS, Higgs Audio v2 q8) + `kokoro-onnx` fallback, `scripts/mlx-speech.py:79-100`, `pyproject.toml:157` | [Blaizzy/mlx-audio releases](https://github.com/Blaizzy/mlx-audio/releases), [Mistral Voxtral 3](https://mistral.ai), [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), [Dia2](https://github.com/nari-labs/dia), [Orpheus-3B](https://huggingface.co/canopylabs), [Chatterbox](https://github.com/resemble-ai/chatterbox), [F5-TTS](https://github.com/SWivid/F5-TTS), [Spark-TTS](https://github.com/SparkAudio/Spark-TTS) | `mlx-audio` v0.6.0–0.6.10 (Oct–Dec 2026: Ming 3.0 TTS, Maya-2 Native TTS, -28% PCM latency), Voxtral TTS 3 (2026-10-20), Chatterbox archived (2026-08) | **1 adopt** (bump `mlx-audio` floor to `0.6.10`), **1 trial** (Maya-2 / Ming 3.0 TTS & Voxtral TTS 3), **4 ignore** (worse/archived/pre-window) |
| 5 | Transcription / ASR | `mlx-audio` Parakeet-TDT-0.6B-v3 + Sortformer 4-spk diarization + `faster-whisper` fallback, `scripts/lib/services.sh:873`, `portal/modules/media/tools/whisper_mcp.py:2-3` | [Mistral Voxtral 3](https://mistral.ai), [NVIDIA Nemotron HF](https://huggingface.co/nvidia), [parakeet-mlx PyPI](https://pypi.org/project/parakeet-mlx/), [Blaizzy/mlx-audio](https://github.com/Blaizzy/mlx-audio/releases), [Kyutai](https://kyutai.org), [Open ASR Leaderboard](https://huggingface.co/spaces/open-asr-leaderboard/open_asr_leaderboard) | Voxtral 3 Transcribe Small/Mini/Realtime (2026-10-20), NVIDIA Nemotron 3.5 Transcribe (2026-10-28, built-in diarization), Moondream Parakeet Ultra/Redux (2026-09, 6.56% WER), `parakeet-mlx` update (2026-11-28), `mlx-audio` 0.6.x Granite-Speech-5.0-2B & Nemotron ASR | **2 trial** (Voxtral 3 Transcribe / Nemotron 3.5 Transcribe, Parakeet Ultra drop-in), **1 ignore** (Kyutai research-only DSM) |
| 6 | OCR / documents | `docling>=2.156.0` (`pyproject.toml:130`, `rag_mcp.py:103`), `python-docx/pptx/openpyxl/pdfplumber` (`document_mcp.py`), opt-in `tesseract-ocr` (`Dockerfile.mcp.ocr:8`, `config/portal.yaml:53`) | [Docling / IBM Granite Docling V2](https://docling.ai), [docling-project/docling](https://github.com/docling-project/docling/releases), [Marker / Datalab](https://github.com/VikParuchuri/marker), [MinerU](https://github.com/opendatalab/MinerU), [olmOCR](https://github.com/allenai/olmocr), [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR), GOT-OCR / dots.ocr / Nanonets-OCR / DeepSeek-OCR / Mistral OCR / Unstructured | **Granite Docling V2** (500M & 2B Apache-2.0 VLM, 2026-11-30), **Docling MCP Server** (2026-09), Docling 2.157.0 (2026-12-08), Marker 2.0 (Indra ONNX + Surya 2.5, Jul 2026) | **2 trial** (Granite Docling V2 500M/2B replacing Tesseract OCR + testing compliance extraction; Marker 2.0 in `extractor_ab`), **2 ignore** (Docling 2.157.0 already allowed; cloud-only / pre-window) |
| 7 | RAG / embedding / rerank | `google/embeddinggemma-2` (`:8946`, `config/backends.yaml:1200`), Qwen3-VL via `mlx-embeddings>=0.1.0` (`:8942`, `pyproject.toml:114`), `lancedb>=0.37.1` (`pyproject.toml:136`) | [MTEB Leaderboard](https://huggingface.co/spaces/mteb/leaderboard), [Google EmbeddingGemma 2](https://blog.google), [Qwen3-Embedding/Reranker](https://huggingface.co/Qwen), [LanceDB](https://lancedb.com), [ColPali/ColQwen](https://github.com/illuin-tech/colpali), jina / bge / nomic / mxbai | EmbeddingGemma 2 (2026-10-06, already seated text-only; also ships 170M vision + 300M audio encoders), Microsoft `harrier-oss` MTEB movers, LanceDB DuckDB native SQL vector integration & Lance v14/v15 (2026-11) | **2 trial** (EmbeddingGemma 2 native vision/audio arms vs Qwen3-VL; LanceDB–DuckDB native SQL vector bridge), **1 trial** (`harrier-oss` MTEB check), **1 ignore** (cloud-only Voyage 4) |
| 8 | Memory | Custom temporal knowledge graph (`graph_memory.py`, `portal/platform/memory/memory_mcp.py:3-14`) on LanceDB + EG2 | [Mem0](https://mem0.ai), [Letta](https://letta.com), [Zep / Graphiti](https://getzep.com), [Cognee](https://github.com/topoteretes/cognee), A-MEM | Mem0 "Dream" background memory consolidation (2026-09), Letta Code git-backed context repos & FrontierMemory, Graphiti bi-temporal tracking + Memory MCP | **1 trial** (adopt "Dream"-style background consolidation + bi-temporal fact validity into `graph_memory.py`), **2 ignore** (cloud-only managed tiers / redundant full rewrites) |
| 9 | Research / browser | Self-hosted `searxng/searxng:latest` (`docker-compose.yml:803`) + Rust **Obscura** pinned `14da23dd` (`deploy/browser-mcp/Dockerfile:15`, `browser_mcp.py:32`) | [SearXNG](https://docs.searxng.org), [h4ckf0r0day/obscura](https://github.com/h4ckf0r0day/obscura/releases), [Crawl4AI](https://github.com/unclecode/crawl4ai/releases), [Firecrawl](https://firecrawl.dev) | Obscura v0.2.3–v0.2.8 (Sept–Dec 2026: V8/iframe stability, Canvas2D, security patches), Crawl4AI v0.9.6 (2026-11, SSRF/isolation security hardening), Firecrawl Local Rust crawler (Q4 2026), SearXNG 2026.12.6+ | **1 adopt** (bump `OBSCURA_REF` to v0.2.8), **1 trial** (Crawl4AI v0.9.6 / Firecrawl Local for structured multi-page deep-research extraction), **1 ignore** (Firecrawl cloud Alexandria) |
| 10 | Coding / agents / orchestration | `code_sandbox_mcp.py` (`dind`), bite-based `orchestration_arm` (`config/portal.yaml:73-362`), `git` MCP `:8950`, coding seats `Qwen3.8-27B` / `Laguna-XS-2.1` / `Inkling-2-Mini` | [OpenCode](https://github.com/anomalyco/opencode), [Aider](https://aider.chat), [OpenHands](https://github.com/All-Hands-AI/OpenHands), [Goose](https://github.com/block/goose), [Cline](https://github.com/cline/cline), [Codex CLI](https://openai.com), [SWE-bench / Terminal-Bench](https://www.swebench.com) | `opencode-native` Rust TUI previews, SWE-bench Pro / Terminal-Bench 4.1 shift; coding models ≤64 GB (`Inkling-2-Mini`, `Ripple-65B-Preview`, `Qwen4-35B-A3B`) already tracked in `LANDSCAPE_20261205.md` | **1 trial** (run pending `Inkling-2-Mini` vs `Qwen3.8-27B` & `Ripple-65B` coding protocols), **2 ignore** (cloud-only Codex GPT-6 / redundant agent harnesses) |
| 11 | Security / detection / redteam / netforensics / binresearch | `pysigma` 1.5.1 (held `<2.0` for Kusto), `yara-python>=4.5` (`pyproject.toml:72-80`), `tshark` (`netforensics_mcp.py:3`), `radare2`/`rizin`/`binwalk`/`unblob` (`Dockerfile.binresearch:16-45`), `Qwen4-35B-A3B` / `Foundation-Sec-8B` | [pySigma](https://github.com/SigmaHQ/pySigma), [YARA-X](https://github.com/VirusTotal/yara-x/releases), [Suricata](https://suricata.io), [Ghidra](https://github.com/NationalSecurityAgency/ghidra/releases), [GhidraMCP](https://github.com/LaurieWired/GhidraMCP), Zeek / Malcolm / Velociraptor / rizin / radare2 / angr / Foundation-Sec / CTIBench | **YARA-X v1.20–1.25.0** (Sept–Nov 2026, Rust rewrite), **Ghidra 12.2** (2026-10-22, Go 1.26, Emulate Function, JDK 25) + GhidraMCP, **Suricata 8.0.8** (2026-10-29, 32 CVE fixes), pySigma YAML security hardening | **2 trial** (YARA-X `yara-x` Python bindings alongside/replacing `yara-python`; Ghidra 12.2 headless + MCP for `binresearch`), **1 ignore** (pySigma 2.x still blocked by Kusto backend per `KNOWN_LIMITATIONS.md:68`) |
| 12 | Vulnintel / MITRE / ICS-OT | Live NVD/EPSS/KEV/OSV/CISA-ICS clients (`vulnintel_mcp.py:53-59`), static ATT&CK/ICS JSON (`mitre_mcp.py`, `mitre_attack_techniques.json`), `scapy` Modbus + heuristics (`icsot_mcp.py:51-79`) | [MITRE ATT&CK](https://attack.mitre.org), [MITRE D3FEND](https://d3fend.mitre.org), [CISA KEV](https://www.cisa.gov/known-exploited-vulnerabilities-catalog), [NVD](https://nvd.nist.gov), [FIRST EPSS](https://www.first.org/epss/), [OSV.dev](https://osv.dev) | **ATT&CK v20** (2026-10-13: AI-enabled techniques, ICS C2/exec, U.S. water utility campaigns; v19 split Defense Evasion → Stealth + Defense Impairment `TA0112`), **D3FEND Ontology v1.6.0** (2026-09), CISA KEV 80+ fall additions | **1 adopt** (refresh `mitre_attack_techniques.json`, `mitre_ics_techniques.json`, and D3FEND snapshot to ATT&CK v20 + D3FEND v1.6.0), **0 ignore** (live feeds already auto-current) |
| 13 | Compliance | `portal/modules/compliance/` (103 files), OSCAL 1.2.3 export (`oscal_export.py:12`), `openpyxl` NERC registry, Docling + EG2/Qwen3-VL | [CISO Assistant](https://github.com/intuitem/ciso-assistant-community/releases), [compliance-trestle](https://github.com/oscal-compass/compliance-trestle/releases), [NIST 800-53 / CSF 2.0](https://csrc.nist.gov), [NERC CIP](https://www.nerc.com) | **CISO Assistant v4.1.0 (2026-10-03) & v4.4.0 (2026-12-05)** (MCP write tools + remote evidence upload, EBIOS RM, BSI C5:2026, ISO/IEC 26585:2026), `compliance-trestle` 4.x path-traversal patches, NERC CIP-003-11 / CIP-015 INSM guidance | **1 trial** (CISO Assistant v4.4.0 MCP integration as GRC/risk-register companion), **1 ignore** (`compliance-trestle` still on OSCAL 1.2.1 vs Portal's 1.2.3) |
| 14 | Data / CAD / OCR-adjacent | `duckdb>=1.1` (`data_mcp.py`, `pyproject.toml:83,138`), `build123d>=0.11.1` + `build123d-mcp>=0.3.90` (`cad_render_mcp.py`, `pyproject.toml:106-107`) | [DuckDB releases](https://duckdb.org), [build123d](https://github.com/gumyr/build123d/releases), [CadQuery](https://github.com/CadQuery/cadquery/releases), [text-to-cad](https://texttocad.dev) | **DuckDB 2.0.0 LTS (2026-10-21) & 2.0.1 LTS (2026-11-20)** (`VARIANT` JSON type, async I/O, multi-writer Quack), **build123d v0.13.0 (2026-09)**, `text-to-cad` v0.11.22 (2026-12, DFM checks) | **1 adopt** (upgrade to DuckDB 2.0.1 LTS & `build123d>=0.13.0`), **1 trial** (`text-to-cad` DFM check patterns in `cad_render_mcp.py`) |
| 15 | Pipeline / engines / Open WebUI / MCP | oMLX `0.8.5`, Ollama `0.40.21`, `mlx>=0.32.2`, `mlx-lm>=0.31.3`, Open WebUI `v0.14.0` (`Dockerfile.openwebui:8`), MCP SDK `mcp>=2.0.0` (`pyproject.toml:52`), `mcp_fleet` (`config/portal.yaml:366-677`) | [jundot/omlx](https://github.com/jundot/omlx/releases), [Ollama](https://github.com/ollama/ollama/releases), [ml-explore/mlx](https://github.com/ml-explore/mlx/releases), [ml-explore/mlx-lm](https://github.com/ml-explore/mlx-lm), [llama.cpp](https://github.com/ggml-org/llama.cpp/releases), [Open WebUI](https://github.com/open-webui/open-webui/releases), [MCP Spec](https://modelcontextprotocol.io) | oMLX `0.8.6rc1` (2026-12-07, DFlash Qwen4, held for `#6233`), Ollama `0.40.x` (`/v1/audio/speech` Phonon, Molmo 3, MedGemma 2, Nemotron 3.5), MLX `0.33.0` / `mlx-swift`, Open WebUI `v0.14.0` (2026-12-07, already pinned; note breaking `/api/v1/system_model` & `async def` tool methods), MCP 2.0 stateless spec (`2026-07-28`, already on `mcp>=2.0.0`), `mcp-server-motherduck` / `GhidraMCP` / `ha-mcp` / `obsidian-blade-mcp` | **1 trial** (oMLX `0.8.6` stable + DFlash once `#6233` closes; audit OWUI v0.14.0 breaking APIs/automations), **1 trial** (Ollama `/v1/audio/speech` Phonon benchmark vs `mlx-speech`), **3 ignore** (rc/already-pinned/already-adopted) |
| 16 | Models (general / reasoning / vision ≤64 GB) | Seated: `Qwen4-35B-A3B`, `Qwen3.8-27B`, `Qwen3.6-35B-A3B`, `Inkling-2-Mini`, `Laguna-XS-2.1`, `Nemotron-3.5-Lightning`, `K2-Horizon-MoVA-36B`, `Gemma-4-{E4B,12B}`, `Granite-4.1-{8B,30B}` (`config/backends.yaml`) | HF orgs: [Qwen](https://huggingface.co/Qwen), [google](https://huggingface.co/google), [meta-llama](https://huggingface.co/meta-llama), [mistralai](https://huggingface.co/mistralai), [deepseek-ai](https://huggingface.co/deepseek-ai), [zai-org](https://huggingface.co/zai-org), [moonshotai](https://huggingface.co/moonshotai), [MiniMaxAI](https://huggingface.co/MiniMaxAI), [ibm-granite](https://huggingface.co/ibm-granite), [microsoft](https://huggingface.co/microsoft), [nvidia](https://huggingface.co/nvidia), [thinkingmachines](https://huggingface.co/thinkingmachines), [allenai](https://huggingface.co/allenai), [CohereLabs](https://huggingface.co/CohereLabs) | **Molmo 3** (4B & 8B open VLM pointing/grounding/3D, 2026-12-03), **MedGemma 2** (E4B & 26B MoE health multimodal, 2026-12-03), **Granite 4.2** & **Granite Vision 5.0** (late Nov 2026, Apache-2.0), **Qwen4-35B-A3B** (2026-12-04, seated), **Inkling 2 Mini** (2026-11-20, seated), **Ripple-65B-Preview** (2026-11-04, tracked), **Olmicro** (2026-11-30), DeepSeek V4.1-Flash (552B), Mistral Large 4 / Small 4 (119B), GLM-5.3 Prime, Kimi K3.1 Pro, MiniMax M3.1 Flash | **3 trial** (Molmo 3 8B for vision/pointing/UI grounding; Granite 4.2 / Granite Vision 5.0 vs Granite 4.1 seats; MedGemma 2 E4B/26B opt-in health persona), **6 ignore** (`no-64gb-arm64` oversized MoEs; `worse` research-only Olmicro) |

---

## Step 1 — Incumbent Inventory

Every area below lists what Portal 5 runs today (model / library / upstream repo + pinned version) with `file:line` references verified against HEAD (`8391abe05`).

1. **Image (`image` / `mflux` MCP `:8933`):**
   - Host-native MFLUX (`mflux >=0.24.0`, `scripts/lib/services.sh:321`) wrapped by `portal/modules/media/tools/mflux_mcp.py:3,54`.
   - Active roster (`portal/modules/media/tools/mflux_mcp.py:83-109`): `flux2-klein` (`flux2-klein-4b`, default T2I, Apache-2.0), `flux3-klein` (`flux3-image-klein`, 16-step distilled, multi-ref editing), `qwen-2.1` (`qwen-image-2.1-turbo`, 8-step), `z-image` (`z-image-turbo`). Default quantize `-q 8` (`mflux_mcp.py:92`), float16 compute (`mflux_mcp.py:96`). Note: `~/.local/bin` already has `mflux-generate-ideogram4`, `mflux-generate-krea2`, `mflux-generate-moss-image`, `mflux-generate-ming`, `mflux-generate-sensenova`, `mflux-upscale-seedvr2` installed in the uv mflux tool env, none wired into `mflux_mcp.py`.
2. **Video (`video` / `video_mlx` MCP `:8935`):**
   - Host-native `ltx-2-mlx` (`https://github.com/dgrauet/ltx-2-mlx`, cloned in `scripts/lib/services.sh:454`) wrapped by `portal/modules/media/tools/video_mlx_mcp.py:3-4,49,61-92`.
   - Default model: `ltx-2.5-q4` (`dgrauet/ltx-2.5-mlx-q4`, `video_mlx_mcp.py:65,88`). Opt-in fallback: `mlx-video` `Anes1032/Wan2.2-TI2V-5B-mlx-q8` (`video_mlx_mcp.py:64,92`).
3. **Music / audio gen (`music` MCP `:8912`):**
   - Host-native ACE-Step (with held `mlx==0.30.6`, `torch==2.10.0`, `transformers==4.57.6` per `KNOWN_LIMITATIONS.md:79-80`) and optional MiniMax fallback via `mlx-audio` (currently blocked by `mlx==0.30.6` vs `mlx-audio==0.6.6` requiring `mlx>=0.32.4`, `KNOWN_LIMITATIONS.md:80-82`), served by `portal/modules/media/tools/music_mcp.py` and `portal/modules/media/tools/music_worker.py`.
4. **Speech TTS (`media` / `tts` MCP `:8916` + host `mlx-speech` `:8918`):**
   - Host-native `scripts/mlx-speech.py:5-9,79-100` (`com.portal5.mlx-speech`, `config/portal.yaml:679-682`) powered by `mlx-audio>=0.4.8` (`pyproject.toml:157`): Kokoro narration (`misaki>=0.1.0`, `phonemizer>=3.4.0`, `pyproject.toml:173,180`), Qwen3-TTS (`qwen3_custom`/`qwen3_design`/`qwen3_base`), and Higgs Audio v2 voice cloning (`mlx-community/higgs-audio-v2-3B-mlx-q8`, `scripts/lib/services.sh:605`, `scripts/mlx-speech.py:100`). Docker fallback `kokoro-onnx>=0.4.0` (`pyproject.toml:61`, `portal/modules/media/tools/tts_mcp.py`).
5. **Transcription / ASR (`media` / `mlx_transcribe` `:8924` + `whisper` `:8915`):**
   - Host-native MLX Transcribe (`config/portal.yaml:515`, `scripts/lib/services.sh:873`): `mlx-community/parakeet-tdt-0.6b-v3` + `mlx-community/diar_sortformer_4spk-v1-fp32` speaker diarization via `mlx-audio>=0.4.8` (`pyproject.toml:157-161`, ungated, no pyannote).
   - Non-Apple-Silicon / Docker fallback: `faster-whisper>=1.0.0` (`pyproject.toml:65`, `portal/modules/media/tools/whisper_mcp.py:2-3,56`).
6. **OCR / documents (`documents` `:8913`, `ocr` `:8940` opt-in):**
   - Documents MCP (`portal/modules/documents/tools/document_mcp.py`, `config/portal.yaml:443`): `python-docx>=1.1.0`, `python-pptx>=0.6.23`, `openpyxl>=3.1.0`, `pdfplumber>=0.11.0`, `markdown>=3.6` (`pyproject.toml:55-59`).
   - Layout-aware extraction for RAG/compliance: `docling>=2.156.0` (`pyproject.toml:130`, `Dockerfile.mcp:69`, `portal/modules/research/tools/rag_mcp.py:95-120`) + `pymupdf>=1.28.2` (`pyproject.toml:86`).
   - Opt-in OCR MCP (`config/portal.yaml:52-53,450`, disabled by default): `Dockerfile.mcp.ocr:7-13` uses `tesseract-ocr` + `PyMuPDF>=1.24`, wrapped by `portal/modules/ocr/tools/ocr_mcp.py`.
7. **RAG / embedding / rerank (`rag` `:8921`, `eg2-embedding` `:8946`, `vl-retrieval` `:8942`):**
   - Single platform text embedder: `google/embeddinggemma-2` (`config/backends.yaml:1200`, `config/portal.yaml:692-695`, `portal/platform/embedding/client.py:1,20`, `contract.py:1-4`, sentence-transformers on host `:8946`).
   - Multimodal VL retrieval / reranker: Qwen3-VL via `mlx-embeddings>=0.1.0` + `mlx-vlm>=0.6.17` + `transformers>=5.16.1` (`pyproject.toml:114-121,147`, `config/portal.yaml:688-691`, host `:8942`).
   - Vector store & chunker: `lancedb>=0.37.1` (`pyproject.toml:136`, `portal/modules/research/tools/rag_mcp.py:3`) + Docling `HybridChunker` (`portal/platform/retrieval/chunking.py:17-20`).
8. **Memory (`memory` MCP `:8920`):**
   - Custom temporal knowledge graph (`portal/platform/memory/memory_mcp.py:3-14`, `graph_memory.py`, `config/portal.yaml:487`) backed by `lancedb>=0.37.1` (`memory_mcp.py:22`) and `google/embeddinggemma-2` (`:8946`). Flat-vector top-K was retired.
9. **Research / browser (`research` `:8922`, `browser` `:8923`, SearXNG `:8088`):**
   - Web search: `portal/modules/research/tools/web_search_mcp.py` backed by self-hosted `searxng/searxng:latest` (`deploy/portal-5/docker-compose.yml:803`).
   - Browser automation: `portal/modules/research/tools/browser_mcp.py:5-6,32` backed by Rust **Obscura** (`https://github.com/h4ckf0r0day/obscura`, pinned commit `14da23ddc432eaf8de6a14b44037626ce6fd9415`, `deploy/browser-mcp/Dockerfile:15-23`, replacing Playwright/Chromium).
10. **Coding / agents / orchestration (`coding` `:8914`, `orchestration`, `git` `:8950`):**
    - Code sandbox MCP: `portal/modules/coding/tools/code_sandbox_mcp.py` (`config/portal.yaml:458`) via privileged `dind` (`KNOWN_LIMITATIONS.md:15-16`).
    - Orchestration arm (`config/portal.yaml:73-362`, `portal/modules/orchestration/`): bite-based planner/executor/checker (`test_fixing`, `detection-engineering`), Telegram `/jarvis` control plane (`config/portal.yaml:136-137`), host-native `git` MCP (`:8950`, `config/portal.yaml:388-396`).
    - Coding seats (`docs/research/LANDSCAPE_20261205.md:14-16`, `config/backends.yaml`): `Qwen3.8-27B-oQ4e-mtp` (with `:opencode` and `:pi` LoRAs, Ollama GGUF `Q4_K_M-ctx96k` fallback), `Laguna-XS-2.1-4bit`, `Qwen3.8-27B-4bit + DFlash2`, `Inkling-2-Mini-oQ4e-mtp`.
11. **Security / detection / redteam / netforensics / binresearch (`security` `:8919`, `detections` `:8932`, `detection` `:8938`, `netforensics` `:8941`, `binresearch` `:8930`, `review` `:8943`):**
    - Detection-as-code (`portal/modules/detection/tools/detection_mcp.py`, `pyproject.toml:72-80`): `pysigma>=0.11` (held at 1.5.1 due to `pysigma-backend-kusto` 1.0.1 `<2.0.0`, `KNOWN_LIMITATIONS.md:68`), `pysigma-backend-{splunk,elasticsearch,kusto,sqlite}`, `yara-python>=4.5`.
    - Netforensics (`portal/modules/netforensics/tools/netforensics_mcp.py:3-7,31-33`): passive PCAP via `tshark` (+ optional Zeek), gated lab-CIDR `nmap`.
    - Binary research (`Dockerfile.binresearch:10-45`, `portal/modules/binary_research/`): `kalilinux/kali-rolling` arm64 static RE — `radare2`, `rizin`, `binutils`, `llvm`, `binwalk`, `yara`, `apktool`, `jadx`, `lief`, `pefile`, `macholib`, `capstone`, `ropper`, `unblob` (no Ghidra/angr in container).
    - Security LLMs (`docs/research/LANDSCAPE_20261205.md:13,21`): `Qwen4-35B-A3B-oQ4e-mtp` (hunt reviewer/investigator), `VulnLLM-R-7B-4bit`, `Foundation-Sec-8B-Reasoning` Q8; Hunt R2 uses DuckDB (`pyproject.toml:138`) + Bully LanceDB (`pyproject.toml:136`).
12. **Vulnintel / MITRE / ICS-OT (`vulnintel` `:8934`, `mitre` `:8929`, `icsot` `:8936`):**
    - Vulnintel (`portal/modules/vulnintel/tools/vulnintel_mcp.py:3-5,53-59`): live read-only HTTPS clients for NVD API v2.0, FIRST EPSS v1, CISA KEV JSON, CISA ICS Advisories RSS (`ics-advisories.xml`), OSV.dev v1, plus clearnet IOC subset.
    - MITRE (`portal/modules/security/tools/mitre_mcp.py:3-4`): local structured JSON snapshots for ATT&CK, ICS ATT&CK, D3FEND, CWE (`portal/modules/security/core/siem/mitre_attack_techniques.json`, `mitre_ics_techniques.json`).
    - ICS/OT (`portal/modules/icsot/tools/icsot_mcp.py:51-79`, `pyproject.toml:69`): passive PCAP dissection via `scapy>=2.5.0` (`scapy.contrib.modbus`) + port/heuristic tagging for DNP3, S7comm, BACnet/IP.
13. **Compliance (`compliance` `:8937`, `compliance-mcp-eval` `:8948`):**
    - `portal/modules/compliance/` (103 files): NERC CIP / NIST 800-53 / CSF 2.0 assessment & reading pipeline, `openpyxl` NERC registry parser (`pyproject.toml:211-215`), Docling + EG2/Qwen3-VL retrieval, OSCAL 1.2.3 export (`portal/modules/compliance/core/oscal_export.py:12`).
14. **Data / CAD / OCR-adjacent (`data` `:8939`, `cad_render` `:8926`):**
    - Data (`portal/modules/data/tools/data_mcp.py`, `pyproject.toml:83`): `duckdb>=1.1` + `pandas>=2.0.0`.
    - CAD (`portal/modules/cad/tools/cad_render_mcp.py`, `pyproject.toml:100-107`, `Dockerfile.cad`): `build123d>=0.11.1`, `build123d-mcp[http]>=0.3.90`, `trimesh[easy]>=4.0.0`, `pyrender>=0.1.45`, `matplotlib>=3.8.0` fallback, `numpy-stl>=3.0.0`.
15. **Pipeline / engines / Open WebUI / MCP (`pipeline` `:9099`, `oMLX` `:8085`, `Ollama` `:11434`, `OWUI` `:8080`, `MCP fleet` `:8912-8950`):**
    - oMLX `0.8.5` (host `~/omlx-live/venv`), Ollama `0.40.21` (host `~/ollama-live/`), `mlx>=0.32.2`, `mlx-lm>=0.31.3`, `mlx-vlm>=0.6.17` (`pyproject.toml:144-151`).
    - Open WebUI pinned to `v0.14.0` (`deploy/portal-5/Dockerfile.openwebui:8`, `docker-compose.yml:240`).
    - MCP Python SDK `mcp>=2.0.0` (`pyproject.toml:52`), external npx servers pinned (`@modelcontextprotocol/server-filesystem@2.4.0`, `mcp-docker-server@1.0.1`, `@upstash/context7-mcp@4.7.3`, `KNOWN_LIMITATIONS.md:54`; `mcp-fetch` and `mcp-server-git` via `uvx --with mcp<2.0.0`, `config/portal.yaml:382,399`).
16. **Models — general / reasoning / vision ≤64 GB (`config/backends.yaml`):**
    - Seated production models (`docs/research/LANDSCAPE_20261205.md:11-23`, `config/backends.yaml`): `Qwen4-35B-A3B-oQ4e-mtp` (hunt, fallback `qwen4:35b-a3b-q4_K_M-ctx128k`), `Qwen3.8-27B-oQ4e-mtp` (`auto-coding`), `Laguna-XS-2.1-4bit`, `Qwen3.6-35B-A3B` (`general-fast`/`general-deep`/compliance), `NVIDIA-Nemotron-3.5-Lightning-30B-A3B` (`auto-daily`), `K2-Horizon-MoVA-36B` (`auto-reasoning`, `config/portal.yaml:130`), `gemma-4-E4B-it-OBLITERATED` Q4 (router), `granite4.1:8b` / `30b` (tool-heavy/security eval), `Inkling-2-Mini-oQ4e-mtp`, `Qwen3.5-9B-oQ4e-mtp`, `gemma-4-12B-it-oQ4e-mtp`.

---

## Step 2 & Step 4 — Per-Area Sweeps & Ranked Shortlists

### 1. Image

**Incumbent:** Host-native MFLUX (`mflux >=0.24.0`, `scripts/lib/services.sh:321`) wrapped by `portal/modules/media/tools/mflux_mcp.py:83-109` (`flux2-klein-4b` default, `flux3-image-klein`, `qwen-image-2.1-turbo`, `z-image-turbo`; `-q 8`, `float16`). Note that `~/.local/bin` already has `mflux-generate-ideogram4`, `mflux-generate-ming`, `mflux-generate-krea2`, `mflux-generate-moss-image`, `mflux-generate-sensenova`, `mflux-generate-iris`, and `mflux-upscale-seedvr2` installed from the `mflux` tool venv, none wired into `mflux_mcp.py`.

**Sources checked:**
- Ideogram HF org & model card: [ideogram-ai/Ideogram-4.6-dev](https://huggingface.co/ideogram-ai/Ideogram-4.6-dev), [ideogram.ai](https://ideogram.ai)
- Community MLX/GGUF ports: [VisualInference MLX](https://huggingface.co/VisualInference), [realrebelai/Ideogram-4.6-Dev_GGUFs](https://huggingface.co/realrebelai/Ideogram-4.6-Dev_GGUFs)
- MFLUX upstream: [mflux-community/mflux](https://github.com/mflux-community/mflux) (migrated from `filipstrand/mflux`)
- Black Forest Labs: [docs.bfl.ml/release-notes](https://docs.bfl.ml/release-notes), [bfl.ai](https://bfl.ai)
- Alibaba Qwen-Image: [qwen.ai](https://qwen.ai), [Qwen HF org](https://huggingface.co/Qwen)
- Tencent HunyuanImage, HiDream, Stability, ByteDance Seedream, Lumina, Sana (NVIDIA), PixArt, OmniGen, MiniMax H3-Image, Ant Group Ming-Image via [Artificial Analysis Image Arena](https://artificialanalysis.ai/text-to-image/arena) and HF org sweeps.

**Ranked shortlist:**
1. **trial — Ideogram 4.6 Dev (open weights, 2026-12-09):** 9.3B flow-matching transformer + Qwen3-VL-8B-Instruct text encoder, native up to 4096×4096, multi-step conversational/JSON editing and strong typography ([ideogram-ai/Ideogram-4.6-dev](https://huggingface.co/ideogram-ai/Ideogram-4.6-dev)). Official FP8 (~21 GB) and NF4 (~14 GB) weights fit 64 GB easily (skip BF16 ~38 GB per quantized-only rule); community MLX packs (`VisualInference/Ideogram-4.6-dev-MLX-*`) and GGUF ladders (`realrebelai/Ideogram-4.6-Dev_GGUFs`) already exist. Licence: Ideogram Community/Non-Commercial Agreement (free for personal/research and commercial <$1M revenue; gated HF repo). **Adoption cost:** add model entry + binary/runner (either MFLUX once `mflux-community/mflux` merges 4.6 Dev or a dedicated MLX runner via `VisualInference` pack) in `portal/modules/media/tools/mflux_mcp.py` and admission weight in `portal/modules/media/tools/_admission.py`.
2. **trial — Ideogram 4.0 (open weights since June 2026; MFLUX CLI already installed):** Already present locally at `~/.local/bin/mflux-generate-ideogram4` via `mflux-community/mflux` ([mflux-community/mflux](https://github.com/mflux-community/mflux)), strong typography on [Artificial Analysis Image Arena](https://artificialanalysis.ai/text-to-image/arena), non-commercial licence permits personal local use ([ideogram.ai](https://ideogram.ai)). **Adoption cost:** trivial — wire `"ideogram4"` into `MFLUX_MODEL_BIN` / `MFLUX_MODELS` in `portal/modules/media/tools/mflux_mcp.py:83-109` and `_admission.py` (or jump directly to 4.6 Dev if MLX support lands first).
3. **trial — MFLUX SeedVR2 upscaler & Ming-Image-0.2-Design (Fall 2026 MFLUX additions):** Both `mflux-upscale-seedvr2` and `mflux-generate-ming` are already installed in `~/.local/bin` via `mflux-community/mflux` ([mflux-community/mflux](https://github.com/mflux-community/mflux)); Ming-Image-0.2-Design ranks near the top of open-weights design/typography on [Artificial Analysis Image Arena](https://artificialanalysis.ai/text-to-image/arena), and SeedVR2 adds a missing local image-upscaling capability. **Adoption cost:** low — expose `upscale_image` tool and/or `ming` roster key in `portal/modules/media/tools/mflux_mcp.py`.
4. **already seated (keep) — FLUX 3 Image Klein (2026-10-15) & Qwen-Image-2.1-Turbo (2026-09-20 / 10-09):** Both landed inside the 90-day window ([bfl.ai](https://bfl.ai), [qwen.ai](https://qwen.ai)) and are already wired in `portal/modules/media/tools/mflux_mcp.py:107-108` (`flux3-image-klein`, `qwen-image-2.1-turbo`). Note: Qwen-Image-2.1 supports native RGBA transparency and up to 10 reference images; verify `mflux_mcp.py` exposes multi-ref edit inputs if needed.
5. **ignore — FLUX 3.1 Image (2026-12-03):** `(cloud-only)` API-only launch, no local open weights ([docs.bfl.ml/release-notes](https://docs.bfl.ml/release-notes)). File: inert.
6. **ignore — Tencent Hy Image 3.5 Preview (2026-09-22):** `(cloud-only)` API preview without local open weights ([Artificial Analysis Image Arena](https://artificialanalysis.ai/text-to-image/arena)). File: inert.
7. **ignore — ByteDance Seedream / NVIDIA Sana / OmniGen / Stability / Lumina / PixArt:** `(cloud-only)` for Seedream API updates; no material 90-day open-weights release surpassing FLUX 3 Klein / Qwen-Image-2.1 / Ideogram 4.6 Dev (`(worse)` or outside 90-day window, e.g. HiDream-O1-Image was May 2026). File: inert.

---

### 2. Video

**Incumbent:** Host-native `ltx-2-mlx` (`dgrauet/ltx-2-mlx` `0.18.0`, `scripts/lib/services.sh:454`) running `dgrauet/ltx-2.5-mlx-q4` (default) plus opt-in `mlx-video` `Anes1032/Wan2.2-TI2V-5B-mlx-q8` (`portal/modules/media/tools/video_mlx_mcp.py:61-92`).

**Sources checked:**
- Lightricks LTX & MLX port: [dgrauet/ltx-2-mlx/releases](https://github.com/dgrauet/ltx-2-mlx/releases), [mlx-community/LTX-2-dev-bf16](https://huggingface.co/mlx-community/LTX-2-dev-bf16)
- `mlx-video`: [Blaizzy/mlx-video](https://github.com/Blaizzy/mlx-video)
- Alibaba Wan (`Wan2.2`, `Wan2.5`, `Wan2.6`): [Wan-AI HF](https://huggingface.co/Wan-AI)
- Tencent HunyuanVideo (`HunyuanVideo 1.5`), Mochi 1, CogVideoX, SkyReels, Magi, MiniMax H3, BFL FLUX 3.1 Video ([docs.bfl.ml/release-notes](https://docs.bfl.ml/release-notes)).

**Ranked shortlist:**
1. **already seated (keep) — `ltx-2-mlx` 0.18.0 / LTX-2.5-q4 (2026-10-22):** Latest release of [dgrauet/ltx-2-mlx](https://github.com/dgrauet/ltx-2-mlx/releases); native synchronized audio+video on Apple Silicon MLX, already the default in `portal/modules/media/tools/video_mlx_mcp.py:65,88`.
2. **trial — HunyuanVideo 1.5 (8.3B open weights):** Compact 8.3B video DiT designed for consumer hardware (24 GB class, fits 64 GB arm64 quantized; [Tencent HF](https://huggingface.co/tencent)). Offers a second high-motion visual lineage alongside LTX-2.5 and Wan2.2-5B. **Adoption cost:** medium — requires PyTorch MPS runner or waiting/contributing an `mlx-video` port (`portal/modules/media/tools/video_mlx_mcp.py:85-95` + `_admission.py`).
3. **ignore — FLUX 3.1 Video (2026-12-09):** `(cloud-only)` BFL API launch, no open weights ([docs.bfl.ml/release-notes](https://docs.bfl.ml/release-notes)). File: inert.
4. **ignore — Wan2.5 / Wan2.6 commercial API tiers & SkyReels / Mochi / CogVideoX / Magi:** `(cloud-only)` for Wan2.5/2.6 hosted tiers; `(worse)` for Mochi 1 / CogVideoX vs seated LTX-2.5 (which adds native synced audio) and Wan2.2-5B, with no new 90-day open-weights release from SkyReels or Magi beating LTX-2.5 on 64 GB arm64. File: inert.

### 3. Music / audio gen

**Incumbent:** Host-native ACE-Step (held at `mlx==0.30.6`, `torch==2.10.0`, `transformers==4.57.6` per `KNOWN_LIMITATIONS.md:79-80`) with an optional MiniMax fallback via `mlx-audio` (currently broken at install time because `mlx-audio==0.6.6` requires `mlx>=0.32.4`, `KNOWN_LIMITATIONS.md:80-82`), served by `portal/modules/media/tools/music_mcp.py` and `portal/modules/media/tools/music_worker.py`.

**Sources checked:**
- [ACE-Step GitHub](https://github.com/ace-step/ACE-Step), [YuE / M-A-P HF](https://huggingface.co/m-a-p), [MiniMax HF](https://huggingface.co/MiniMaxAI), [DiffRhythm](https://github.com/ASLP-lab/DiffRhythm), [Stability AI Stable Audio Open](https://huggingface.co/stabilityai).

**Ranked shortlist:**
1. **trial — YuE2 (3B, September 2026):** M-A-P / HKUST open-weight 3B model adding symbolic score planning (melody + chord drafting before rendering 48 kHz stereo audio) and top marks on WildSongBench ([m-a-p HF](https://huggingface.co/m-a-p)). Licence: CC-BY-NC-4.0 with individual creator exemption (permits personal local use). Fits 64 GB arm64 easily (3B). **Adoption cost:** medium — new model backend (PyTorch MPS or MLX port) in `portal/modules/media/tools/music_worker.py` and `scripts/lib/services.sh`.
2. **trial — ACE-Step v1.5 / XL (4B DiT, MIT) + unblocking the `mlx` hold:** Adds up to 10-minute full songs, 50+ languages, internal LM structural planning, inpainting/covers/vocal-to-BGM separation under MIT ([ace-step/ACE-Step](https://github.com/ace-step/ACE-Step)). Upgrading the music venv core (`mlx>=0.32.4`, `torch>=2.13`, `transformers>=5.10`) also closes `P5-ENGINE-CORE-001` (`KNOWN_LIMITATIONS.md:79-82`) and restores the MiniMax Music 3 (8B open weights, Aug 2026, commercial community licence) fallback via `mlx-audio`. **Adoption cost:** medium — maintenance-window venv rebuild in `scripts/engine_install_plan.py` and `scripts/lib/services.sh`.
3. **ignore — Stable Audio Open & DiffRhythm 2:** `(worse)` Stable Audio Open targets short stems/SFX rather than full vocal songs; DiffRhythm 2 (late 2025, pre-window) requires non-commercial style encoders and is superseded on full-song quality by ACE-Step 1.5 XL and YuE2. File: inert.

---

### 4. Speech TTS

**Incumbent:** Host-native `scripts/mlx-speech.py:79-100` (`:8918`) running `mlx-audio>=0.4.8` (`pyproject.toml:157`) with Kokoro narration, Qwen3-TTS, and Higgs Audio v2 voice cloning (`mlx-community/higgs-audio-v2-3B-mlx-q8`, `scripts/lib/services.sh:605`), plus Docker `kokoro-onnx` fallback (`portal/modules/media/tools/tts_mcp.py`).

**Sources checked:**
- [Blaizzy/mlx-audio releases](https://github.com/Blaizzy/mlx-audio/releases), [mlx-audio PyPI](https://pypi.org/project/mlx-audio/), [Mistral AI](https://mistral.ai), [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), [Sesame CSM-1B](https://huggingface.co/sesame), [Dia2](https://github.com/nari-labs/dia), [Orpheus-3B](https://huggingface.co/canopylabs), [Chatterbox](https://github.com/resemble-ai/chatterbox), [F5-TTS](https://github.com/SWivid/F5-TTS), [Spark-TTS](https://github.com/SparkAudio/Spark-TTS), [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS).

**Ranked shortlist:**
1. **adopt — `mlx-audio` 0.6.10 (Oct–Dec 2026):** `mlx-audio` shipped 0.6.0–0.6.10 in the 90-day window ([Blaizzy/mlx-audio/releases](https://github.com/Blaizzy/mlx-audio/releases)), adding bulk PCM optimizations (~28% faster round-trip audio I/O), Ming 3.0 TTS, Maya-2 Native TTS, and subtitle timestamp fixes. Pure Apple Silicon MLX, Apache/MIT. **File:** `pyproject.toml:157` (bump floor `mlx-audio>=0.4.8` → `>=0.6.10` after live speech smoke).
2. **trial — Maya-2 Native TTS / Ming 3.0 TTS (via `mlx-audio` 0.6.x) & Voxtral TTS 3 (2026-10-20):** Maya-2 and Ming 3.0 are already native in `mlx-audio` 0.6.3+ ([Blaizzy/mlx-audio/releases](https://github.com/Blaizzy/mlx-audio/releases)); Mistral's Voxtral TTS 3 launched 2026-10-20 alongside the Voxtral 3 audio family ([mistral.ai](https://mistral.ai)). **Adoption cost:** low for Maya-2/Ming 3.0 (add backend key in `scripts/mlx-speech.py:79-100`); medium for Voxtral TTS 3 (verify open-weight download vs Public Preview API before wiring).
3. **ignore — Chatterbox (Resemble AI):** `(worse)` Officially retired and archived by Resemble AI in August 2026 ([resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox)). Portal already moved cloning to Higgs Audio v2 (`scripts/mlx-speech.py:100`). File: inert (optional cleanup of legacy `MLX_CHATTERBOX_MODEL` alias).
4. **ignore — Sesame CSM-1B, Dia2, Orpheus-3B, F5-TTS, Spark-TTS, Kokoro-82M updates:** `(worse)` Pre-window base releases (2025 / early 2026) with no new 90-day base checkpoint beating Portal's existing Kokoro + Qwen3-TTS + Higgs Audio v2 stack on MLX. File: inert.

---

### 5. Transcription / ASR

**Incumbent:** Host-native MLX Transcribe (`:8924`, `scripts/lib/services.sh:873`) running `mlx-community/parakeet-tdt-0.6b-v3` + `mlx-community/diar_sortformer_4spk-v1-fp32` via `mlx-audio>=0.4.8` (`pyproject.toml:157-161`), with Docker `faster-whisper>=1.0.0` fallback (`portal/modules/media/tools/whisper_mcp.py:2-3`).

**Sources checked:**
- [Mistral AI Voxtral 3](https://mistral.ai), [NVIDIA HF](https://huggingface.co/nvidia), [parakeet-mlx PyPI](https://pypi.org/project/parakeet-mlx/), [Blaizzy/mlx-audio releases](https://github.com/Blaizzy/mlx-audio/releases), [Kyutai](https://kyutai.org), [Open ASR Leaderboard](https://huggingface.co/spaces/open-asr-leaderboard/open_asr_leaderboard), pyannote / mlx-whisper.

**Ranked shortlist:**
1. **trial — Mistral Voxtral 3 Transcribe (Small / Mini / Realtime, 2026-10-20) & NVIDIA Nemotron 3.5 Transcribe (2026-10-28):** Both landed inside the 90-day window with built-in speaker diarization and 40–50+ language coverage: Voxtral Small Transcribe 3 reports ~2.1% accent WER ([mistral.ai](https://mistral.ai)); Nemotron 3.5 Transcribe pairs a 600M speech encoder with Nemotron 3.5 Lightning for long-form pass transcription + diarization ([huggingface.co/nvidia](https://huggingface.co/nvidia)), and `mlx-audio` 0.6.4–0.6.9 already added preliminary Nemotron ASR support ([Blaizzy/mlx-audio/releases](https://github.com/Blaizzy/mlx-audio/releases)). **Adoption cost:** low–medium — once `mlx-audio` 0.6.10+ finalizes Nemotron/Voxtral weights on MLX, test against Parakeet-v3 + Sortformer in `scripts/lib/services.sh:873` and the MLX transcribe host service.
2. **trial — Moondream Parakeet Ultra / Redux (September 2026) & `Granite-Speech-5.0-2B` (`mlx-audio` 0.6.3):** Parakeet Ultra scored 6.56% WER on the [Open ASR Leaderboard](https://huggingface.co/spaces/open-asr-leaderboard/open_asr_leaderboard) (retrained Parakeet architecture, drop-in class for `parakeet-mlx`, which updated 2026-11-28 on [PyPI](https://pypi.org/project/parakeet-mlx/)); Granite-Speech-5.0-2B is already supported in `mlx-audio` 0.6.3+. **Adoption cost:** low — swap model ID in `MLX_PARAKEET_MODEL` (`scripts/lib/services.sh:873`) and A/B WER on real audio.
3. **ignore — Kyutai Delayed Streams Modeling (DSM) papers / pyannote / mlx-whisper:** `(worse)` Kyutai's Fall 2026 activity is research distillation papers rather than a drop-in local ASR checkpoint replacing Parakeet+Sortformer ([kyutai.org](https://kyutai.org)); pyannote remains gated (Portal intentionally uses ungated Sortformer, `pyproject.toml:159-160`); `mlx-whisper` is slower/less accurate than Parakeet-v3 on Apple Silicon. File: inert.

### 6. OCR / documents

**Incumbent:** `docling>=2.156.0` (`pyproject.toml:130`, `Dockerfile.mcp:69`, `portal/modules/research/tools/rag_mcp.py:103`) + `pymupdf>=1.28.2` for layout-aware extraction; `python-docx`/`python-pptx`/`openpyxl`/`pdfplumber` (`portal/modules/documents/tools/document_mcp.py`); opt-in `ocr` MCP (`config/portal.yaml:53`, disabled by default) running legacy `tesseract-ocr` (`Dockerfile.mcp.ocr:8`, `portal/modules/ocr/tools/ocr_mcp.py`).

**Sources checked:**
- [Docling](https://docling.ai), [docling-project/docling releases](https://github.com/docling-project/docling/releases)
- [Marker / Datalab](https://github.com/VikParuchuri/marker), [MinerU](https://github.com/opendatalab/MinerU), [olmOCR](https://github.com/allenai/olmocr), [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR), GOT-OCR, dots.ocr, Nanonets-OCR, DeepSeek-OCR, Mistral OCR, Unstructured.

**Ranked shortlist:**
1. **trial — IBM Granite Docling V2 (500M & 2B, 2026-11-30):** Apache-2.0 open-weight end-to-end VLM document-to-DocLang models converting full page images to structured markup (tables, formulas, code blocks, reading order) in a single pass; 500M reaches ~18.4 pages/sec, 2B targets dense complex layouts ([docling.ai](https://docling.ai)). Fits 64 GB arm64 easily (0.5B/2B). Directly addresses both Portal's outdated `tesseract-ocr` opt-in container (`Dockerfile.mcp.ocr:8`) and the compliance-corpus extractor gap (`extractor_ab` module, `config/portal.yaml:38-39`). **Adoption cost:** low–medium — integrate Granite Docling V2 into `portal/modules/ocr/tools/ocr_mcp.py` (or host MLX/vlm runner) and benchmark in `portal/modules/extractor_ab/harness.py`.
2. **trial — Marker 2.0 (Indra ONNX + Surya 2.5, Jul 2026, active late-2026 adoption):** Apache-2.0 multi-mode (`no_ocr`/`fast`/`balanced`) in-process ONNX PDF-to-Markdown/JSON pipeline ([VikParuchuri/marker](https://github.com/VikParuchuri/marker)). Worth testing as a second arm in `portal/modules/extractor_ab/` against Docling on dense NERC CIP PDFs. **Adoption cost:** low (isolated to `extractor_ab` evaluation first).
3. **already covered / ignore — Docling 2.157.0 (2026-12-08) & Docling MCP Server (2026-09):** `pyproject.toml:130` (`docling>=2.156.0`) already resolves 2.157.0; Portal's `rag_mcp.py` + `document_mcp.py` already wrap Docling with workspace sandboxing and LanceDB ingest, so upstream Docling MCP would be `(worse)` (loses Portal workspace/eval_scope/LanceDB wiring). File: inert.
4. **ignore — Mistral OCR (cloud API), Unstructured, GOT-OCR / dots.ocr / Nanonets-OCR / DeepSeek-OCR / MinerU / olmOCR / PaddleOCR-VL:** `(cloud-only)` for Mistral OCR API; no 90-day open release outperforming Granite Docling V2 (2026-11-30) on Apache-2.0 + Apple Silicon integration (`(worse)` on ecosystem fit vs Portal's existing Docling stack). File: inert.

---

### 7. RAG / embedding / rerank

**Incumbent:** Single platform embedder `google/embeddinggemma-2` (`:8946`, `config/backends.yaml:1200`, `portal/platform/embedding/contract.py:1-4`, currently text-only), Qwen3-VL multimodal retrieval/reranker via `mlx-embeddings>=0.1.0` (`:8942`, `pyproject.toml:114`), and `lancedb>=0.37.1` (`pyproject.toml:136`) + Docling `HybridChunker` (`portal/platform/retrieval/chunking.py:17-20`).

**Sources checked:**
- [MTEB Leaderboard](https://huggingface.co/spaces/mteb/leaderboard), [Google EmbeddingGemma 2](https://blog.google), [Qwen3-Embedding/Reranker](https://huggingface.co/Qwen), [LanceDB](https://lancedb.com), [ColPali/ColQwen](https://github.com/illuin-tech/colpali), jina, bge, nomic, mxbai.

**Ranked shortlist:**
1. **trial — EmbeddingGemma 2 native vision (170M) & audio (300M) encoders (released 2026-10-06):** Portal already runs `google/embeddinggemma-2` (`:8946`), which is Apache-2.0 and natively maps text, code, images, video, and audio into one unified 768-d Matryoshka space ([blog.google](https://blog.google)), yet `portal/platform/embedding/contract.py:12` uses text-only prefixes and maintains a separate `:8942` Qwen3-VL service for page images. **Adoption cost:** low–medium — test whether EG2's native 170M vision arm can handle figure-page retrieval (`T2-RAG-TAU-001`, `KNOWN_LIMITATIONS.md:233`) or add audio-clip search to `:8946` without a second model. **Files:** `portal/platform/embedding/contract.py`, `portal/platform/retrieval/fusion.py`.
2. **trial — LanceDB–DuckDB native SQL vector integration (LanceDB Q4 2026 / Lance v14–v15):** LanceDB added tight DuckDB SQL vector retrieval ([lancedb.com](https://lancedb.com)). Portal already uses both LanceDB (memory, RAG, Bully) and DuckDB (data MCP `:8939`, Hunt R2 notables, `pyproject.toml:83,136-138`). **Adoption cost:** low — evaluate zero-copy SQL+vector joins in `portal/modules/data/tools/data_mcp.py` and `portal/modules/security/core/hunt/`.
3. **trial — Microsoft `harrier-oss` (MTEB English/Multilingual v2 open leader):** Strong late-2026 open-weight MTEB mover alongside Qwen3-Embedding ([MTEB Leaderboard](https://huggingface.co/spaces/mteb/leaderboard)). Worth tracking for a future compliance-retrieval A/B if EG2 recall plateaus. **Adoption cost:** medium (full corpus re-embed + τ re-calibration per `T2-RAG-TAU-001`).
4. **ignore — Voyage 4 Large / jina / bge / nomic / mxbai / ColPali:** `(cloud-only)` for Voyage 4 Large; `(worse)` for older bge/nomic/mxbai vs EG2 + Qwen3-VL on MTEB/multimodal; ColPali/ColQwen multi-vector late-interaction adds large per-page index overhead without a new 90-day MLX release beating Qwen3-VL/EG2 on Portal's figure-scoped corpus. File: inert.

---

### 8. Memory

**Incumbent:** Custom temporal knowledge graph (`portal/platform/memory/memory_mcp.py:3-14`, `graph_memory.py`, `:8920`) backed by LanceDB and `google/embeddinggemma-2` (`:8946`).

**Sources checked:**
- [Mem0](https://mem0.ai), [Letta](https://letta.com), [Zep / Graphiti](https://getzep.com), [Cognee](https://github.com/topoteretes/cognee), A-MEM.

**Ranked shortlist:**
1. **trial — Background memory consolidation ("Dream" pattern) + bi-temporal fact validity:** Two architectural features matured across open memory systems in Q4 2026: Mem0's background *Dream* consolidation to prune stale/redundant memories and reduce token bloat ([mem0.ai](https://mem0.ai)), and Graphiti's bi-temporal tracking (separating event occurrence time from fact validity window, Apache-2.0, [getzep.com](https://getzep.com)). Portal's `graph_memory.py` already owns a LanceDB-backed temporal graph, so adopting these two patterns natively avoids adding an external daemon or graph DB. **Adoption cost:** low–medium — add periodic consolidation job + `valid_from`/`valid_to` edges in `portal/platform/memory/graph_memory.py`.
2. **ignore — Mem0 Cloud / Zep Managed Context Lake / Letta Code / Cognee / A-MEM:** `(cloud-only)` for Mem0 Cloud and Zep managed tiers; `(worse)` to replace Portal's embedded zero-daemon LanceDB `graph_memory.py` with Letta's full stateful agent harness or Cognee's heavier external graph-DB stack (CLAUDE.md: Pipeline is stateless, Open WebUI owns conversation state). File: inert.

---

### 9. Research / browser

**Incumbent:** Self-hosted `searxng/searxng:latest` (`deploy/portal-5/docker-compose.yml:803`, `:8088`) + `portal/modules/research/tools/web_search_mcp.py` (`:8922`); Rust **Obscura** (`h4ckf0r0day/obscura`, pinned commit `14da23ddc432eaf8de6a14b44037626ce6fd9415` in `deploy/browser-mcp/Dockerfile:15`) wrapped by `portal/modules/research/tools/browser_mcp.py` (`:8923`).

**Sources checked:**
- [SearXNG](https://docs.searxng.org), [h4ckf0r0day/obscura releases](https://github.com/h4ckf0r0day/obscura/releases), [Crawl4AI releases](https://github.com/unclecode/crawl4ai/releases), [Firecrawl](https://firecrawl.dev).

**Ranked shortlist:**
1. **adopt — Bump Obscura pin to v0.2.8 (December 2026):** Obscura shipped v0.2.3 → v0.2.8 across Sept–Dec 2026 with V8/iframe stability, lower memory footprint, Canvas2D fixes, and dependency security advisory patches ([h4ckf0r0day/obscura/releases](https://github.com/h4ckf0r0day/obscura/releases)). Pure Rust, arm64 Linux Docker build already proven. **File:** `deploy/browser-mcp/Dockerfile:15` (`ARG OBSCURA_REF=...`), followed by Phase 0 browser smoke.
2. **trial — Crawl4AI v0.9.6 (2026-11) or Firecrawl Local (Q4 2026 Rust crawler) for structured deep-research scraping:** Crawl4AI v0.9.6 shipped coordinated security hardening (closing Docker SSRF, browser context leaks, and ReDoS; Apache-2.0, [unclecode/crawl4ai/releases](https://github.com/unclecode/crawl4ai/releases)); Firecrawl shipped a local Rust crawler (`Firecrawl Local`, [firecrawl.dev](https://firecrawl.dev)). Either could upgrade `web_search_mcp.py` / `browser_mcp.py` from single-page fetch to clean multi-page LLM-ready Markdown extraction for deep research. **Adoption cost:** medium — add a crawl endpoint or container service under `portal/modules/research/tools/web_search_mcp.py`.
3. **ignore — Firecrawl Cloud / Alexandria:** `(cloud-only)` proprietary cloud API/data waterfalls ([firecrawl.dev](https://firecrawl.dev)). File: inert.
4. **already current (keep) — SearXNG (`2026.12.6+` rolling):** `docker-compose.yml:803` tracks `searxng/searxng:latest` ([docs.searxng.org](https://docs.searxng.org)); note upstream shift to Valkey-backed internal limiter if rate-limiting is enabled later. File: inert.

### 10. Coding / agents / orchestration

**Incumbent:** `portal/modules/coding/tools/code_sandbox_mcp.py` (`:8914`, privileged DinD per `KNOWN_LIMITATIONS.md:15-16`), bite-based `orchestration_arm` (`config/portal.yaml:73-362`), host-native `git` MCP (`:8950`, `config/portal.yaml:388-396`), coding seats `Qwen3.8-27B-oQ4e-mtp` (`:opencode`/`:pi` LoRAs), `Laguna-XS-2.1-4bit`, and `Inkling-2-Mini-oQ4e-mtp`.

**Sources checked:**
- [OpenCode](https://github.com/anomalyco/opencode), [Aider](https://aider.chat), [OpenHands](https://github.com/All-Hands-AI/OpenHands), [Goose](https://github.com/block/goose), [Cline](https://github.com/cline/cline), [OpenAI Codex CLI](https://openai.com), [SWE-bench](https://www.swebench.com).

**Ranked shortlist:**
1. **trial — Execute already-written coding seat A/Bs (`Inkling-2-Mini`, `Ripple-65B-Preview`, `Qwen4-35B-A3B`) against SWE-bench Pro / Terminal-Bench 4.1 style tasks:** Evaluation standards shifted in late 2026 from single-file SWE-bench Verified toward multi-file SWE-bench Pro and Terminal-Bench 4.1 ([swebench.com](https://www.swebench.com)). No new ≤64 GB coding model beyond those already recorded in `docs/research/LANDSCAPE_20261205.md` (`Inkling-2-Mini`, `Ripple-65B-Preview`, `Qwen4-35B-A3B`) displaced `Qwen3.8-27B` in this window. **Files:** `config/backends.yaml` (after live A/B receipts).
2. **ignore — OpenAI Codex CLI (GPT-6 / GPT-6.2 Sol):** `(cloud-only)` frontier cloud models ([openai.com](https://openai.com)). File: inert.
3. **ignore — Replacing Portal's `orchestration_arm` with OpenHands / Goose / Aider / Cline:** `(worse)` Portal's `orchestration_arm` is specifically built for local-seat bite verification, Gate C calibration, and Telegram `/jarvis` control (`config/portal.yaml:73-362`), while OpenCode is already supported externally via `:opencode` LoRA adapters. File: inert.

---

### 11. Security / detection / redteam / netforensics / binresearch

**Incumbent:** `pysigma` 1.5.1 (held `<2.0` due to `pysigma-backend-kusto` 1.0.1, `KNOWN_LIMITATIONS.md:68`), `yara-python>=4.5` (`pyproject.toml:72-80`), `tshark` (+ optional Zeek) (`portal/modules/netforensics/tools/netforensics_mcp.py:3`), `radare2`/`rizin`/`binwalk`/`unblob`/`yara` (`Dockerfile.binresearch:16-45`), and security LLMs `Qwen4-35B-A3B`, `VulnLLM-R-7B-4bit`, `Foundation-Sec-8B-Reasoning`.

**Sources checked:**
- [pySigma](https://github.com/SigmaHQ/pySigma), [YARA-X releases](https://github.com/VirusTotal/yara-x/releases), [Suricata](https://suricata.io), [Ghidra releases](https://github.com/NationalSecurityAgency/ghidra/releases), [GhidraMCP](https://github.com/LaurieWired/GhidraMCP), Zeek, Malcolm, Velociraptor, rizin, radare2, angr, Foundation-Sec, CTIBench.

**Ranked shortlist:**
1. **trial — YARA-X (`v1.20.0` → `v1.25.0`, Sept–Nov 2026):** VirusTotal's Rust successor to legacy C `yara` shipped rapid releases through `v1.25.0` (Nov 2026: `--ignore-invalid-rules`, 64-bit integer helpers `int64`/`uint64`, multi-threading safety, official Python bindings `yara-x`, Apache-2.0, arm64 native; [VirusTotal/yara-x/releases](https://github.com/VirusTotal/yara-x/releases)). Legacy `yara-python>=4.5` (`pyproject.toml:80`) is maintenance-mode. **Adoption cost:** low–medium — add `yara-x` validator/scanner path alongside or replacing `yara-python` in `portal/modules/detection/tools/detection_mcp.py` and `Dockerfile.binresearch:18`.
2. **trial — Ghidra 12.2 (2026-10-22) + GhidraMCP (headless decompilation):** Ghidra 12.2 added Golang 1.26.0 binary analysis, Variables Viewer, Tenet++ traces, and Emulate Function (Apache-2.0, requires JDK 25, arm64 JVM supported; [NationalSecurityAgency/ghidra/releases](https://github.com/NationalSecurityAgency/ghidra/releases)). `Dockerfile.binresearch` currently ships only `radare2`/`rizin` with no decompiler; pairing Ghidra 12.2 headless with [GhidraMCP](https://github.com/LaurieWired/GhidraMCP) gives `binresearch` real C/Go pseudocode decompilation and xref tools. **Adoption cost:** medium — larger container image (JDK 25 + Ghidra headless) or opt-in MCP service in `Dockerfile.binresearch` / `portal/modules/binary_research/`.
3. **adopt (if Suricata installed) / note — Suricata 8.0.8 (2026-10-29):** Patched 32 vulnerabilities (6 high) found via AI-assisted auditing ([suricata.io](https://suricata.io)). Portal's `netforensics_mcp.py` currently uses `tshark` (+ optional Zeek), not Suricata; if Suricata PCAP alert replay is ever added, pin `>=8.0.8`.
4. **ignore — pySigma 2.x upgrade:** `(worse)` Currently breaks KQL conversion because `pysigma-backend-kusto` 1.0.1 still requires `pysigma<2.0.0` (`KNOWN_LIMITATIONS.md:68`). File: inert until Kusto backend supports pySigma 2.x.
5. **ignore — Zeek / Malcolm / Velociraptor / rizin / radare2 / angr / Foundation-Sec / CTIBench:** No 90-day flagship release superseding current `binresearch` / `netforensics` / `Qwen4-35B-A3B` incumbents (`(worse)` or unchanged; `Foundation-Sec` had no newer weight release). File: inert.

---

### 12. Vulnintel / MITRE / ICS-OT

**Incumbent:** Live read-only HTTPS clients for NVD v2.0, FIRST EPSS v1, CISA KEV JSON, CISA ICS Advisories RSS, and OSV.dev v1 (`portal/modules/vulnintel/tools/vulnintel_mcp.py:53-59`); static local JSON snapshots for MITRE ATT&CK / ICS ATT&CK / D3FEND / CWE (`portal/modules/security/tools/mitre_mcp.py`, `portal/modules/security/core/siem/mitre_attack_techniques.json`, `mitre_ics_techniques.json`); passive PCAP `scapy` Modbus + port heuristics (`portal/modules/icsot/tools/icsot_mcp.py:51-79`).

**Sources checked:**
- [MITRE ATT&CK](https://attack.mitre.org), [MITRE D3FEND](https://d3fend.mitre.org), [CISA KEV](https://www.cisa.gov/known-exploited-vulnerabilities-catalog), [NVD](https://nvd.nist.gov), [FIRST EPSS](https://www.first.org/epss/), [OSV.dev](https://osv.dev).

**Ranked shortlist:**
1. **adopt — Refresh local MITRE ATT&CK & D3FEND snapshots to ATT&CK v20 (2026-10-13) and D3FEND Ontology v1.6.0 (2026-09):** MITRE released **ATT&CK v20** on 2026-10-13 (AI-focused & AI-enabled Enterprise techniques, new ICS execution & C2 techniques, U.S. water utility and AI-assisted campaigns; [attack.mitre.org](https://attack.mitre.org)), following v19's split of Defense Evasion into Stealth (`TA0005`) and Defense Impairment (`TA0112`). Verification on HEAD: `portal/modules/security/core/siem/mitre_attack_techniques.json` has **0** matches for `TA0112` / `defense-impairment`, confirming Portal's snapshot is at least two major ATT&CK versions stale (≤v18). D3FEND also reached **Ontology v1.6.0** in late September 2026 ([d3fend.mitre.org](https://d3fend.mitre.org)). Apache-2.0 / MITRE open data. **Files:** `portal/modules/security/core/siem/mitre_attack_techniques.json`, `mitre_ics_techniques.json`, and `portal/modules/security/tools/mitre_mcp.py` (add a snapshot version stamp).
2. **already current (keep) — NVD / EPSS / CISA KEV / OSV.dev / CISA ICS RSS:** `vulnintel_mcp.py:53-59` queries live APIs directly (capturing the 80+ Q4 2026 CISA KEV additions automatically, [cisa.gov](https://www.cisa.gov/known-exploited-vulnerabilities-catalog)); no breaking API schema changes reported in the 90-day window. File: inert.

---

### 13. Compliance

**Incumbent:** `portal/modules/compliance/` (103 files) providing NERC CIP / NIST 800-53 / CSF 2.0 reading, assessment, gap analysis, and OSCAL 1.2.3 export (`portal/modules/compliance/core/oscal_export.py:12`).

**Sources checked:**
- [CISO Assistant releases](https://github.com/intuitem/ciso-assistant-community/releases), [compliance-trestle releases](https://github.com/oscal-compass/compliance-trestle/releases), [NIST 800-53 / CSF 2.0](https://csrc.nist.gov), [NERC CIP](https://www.nerc.com).

**Ranked shortlist:**
1. **trial — CISO Assistant v4.1.0 (2026-10-03) / v4.4.0 (2026-12-05) MCP GRC integration:** Open-source self-hostable GRC platform that added **MCP write tools for full risk reviews** (v4.1.0), **remote MCP evidence file uploads** (v4.4.0), EBIOS RM rework, BSI C5:2026, and ISO/IEC 26585:2026 ([intuitem/ciso-assistant-community](https://github.com/intuitem/ciso-assistant-community/releases)). Portal's `compliance` module excels at grounded regulatory reading and OSCAL export, but has no persistent risk register or multi-framework audit tracker. **Adoption cost:** medium — run CISO Assistant as an optional Docker profile and wire its MCP endpoint into `config/portal.yaml` `mcp_fleet` (see also New Module Candidates).
2. **note (corpus watch) — NERC CIP-003-11 & CIP-015 (INSM):** Regulatory focus shifted in Q4 2026 toward CIP-003-11 (expanding low-impact BES controls from remote-only to all electronic access vectors) and CIP-015 INSM preparation ([nerc.com](https://www.nerc.com)). Ensure the local NERC registry sync (`openpyxl` parser) ingests CIP-003-11 / CIP-015 drafts when published.
3. **ignore — `compliance-trestle` 4.x:** `(worse)` Still targets OSCAL 1.2.1 ([oscal-compass/compliance-trestle](https://github.com/oscal-compass/compliance-trestle/releases)), whereas Portal's `oscal_export.py:12` already emits OSCAL 1.2.3 natively without trestle's heavy dependency tree. File: inert.

---

### 14. Data / CAD / OCR-adjacent

**Incumbent:** `duckdb>=1.1` + `pandas>=2.0.0` (`portal/modules/data/tools/data_mcp.py`, `pyproject.toml:83,138`); `build123d>=0.11.1` + `build123d-mcp[http]>=0.3.90` + `trimesh`/`pyrender`/`matplotlib` (`portal/modules/cad/tools/cad_render_mcp.py`, `pyproject.toml:100-107`, `Dockerfile.cad`).

**Sources checked:**
- [DuckDB releases](https://duckdb.org), [build123d releases](https://github.com/gumyr/build123d/releases), [CadQuery releases](https://github.com/CadQuery/cadquery/releases), [text-to-cad](https://texttocad.dev).

**Ranked shortlist:**
1. **adopt — DuckDB 2.0.1 LTS ("Cinnamon Teal", 2026-10-21 / 2026-11-20):** Major LTS release introducing a native `VARIANT` type (ideal for semi-structured Splunk/JSON logs in Hunt R2 and `data_mcp.py`), async I/O, multi-writer Quack protocol, and extended LTS lifecycle (1.4 LTS ended 2026-11-17; [duckdb.org](https://duckdb.org)). MIT licence, arm64 native wheels. **Files:** `pyproject.toml:83,138,189` (bump floor after checking storage-format migration for existing `.duckdb` files in Hunt R2).
2. **adopt — `build123d` v0.13.0 (September 2026):** Improved geometric selection and tighter programmatic controls explicitly beneficial for LLM-authored B-rep CAD scripts (Apache-2.0, arm64 wheels; [gumyr/build123d/releases](https://github.com/gumyr/build123d/releases)). **Files:** `pyproject.toml:106` (`build123d>=0.13.0`) and `Dockerfile.cad`.
3. **trial — `text-to-cad` (v0.11.22, December 2026) DFM verification patterns:** Open-source agent CAD framework producing STEP/STL/3MF with built-in Design-for-Manufacturing (DFM) checks ([texttocad.dev](https://texttocad.dev)). **Adoption cost:** low — evaluate adding its DFM geometry checks (wall thickness, overhang, manifold validation) to `portal/modules/cad/tools/mesh_validator.py`.

### 15. Pipeline / engines / Open WebUI / MCP

**Incumbent:** oMLX `0.8.5` (host `~/omlx-live/venv`), Ollama `0.40.21` (host `~/ollama-live/`), `mlx>=0.32.2`, `mlx-lm>=0.31.3`, `mlx-vlm>=0.6.17` (`pyproject.toml:144-151`), Open WebUI `v0.14.0` (`deploy/portal-5/Dockerfile.openwebui:8`), MCP SDK `mcp>=2.0.0` (`pyproject.toml:52`), and 30+ MCP servers in `config/portal.yaml:366-677`.

**Sources checked:**
- [jundot/omlx releases](https://github.com/jundot/omlx/releases), [Ollama releases](https://github.com/ollama/ollama/releases), [ml-explore/mlx](https://github.com/ml-explore/mlx/releases), [ml-explore/mlx-lm](https://github.com/ml-explore/mlx-lm), [llama.cpp](https://github.com/ggml-org/llama.cpp/releases), [Open WebUI releases](https://github.com/open-webui/open-webui/releases), [Model Context Protocol](https://modelcontextprotocol.io).

**Ranked shortlist:**
1. **trial (gated on stable) — oMLX `0.8.6` stable + Qwen4 DFlash2:** Already tracked in `LANDSCAPE_20261210.md` (`v0.8.6rc1` 2026-12-07 adds Qwen4 DFlash2 +30–44% decode on vendor M3 Ultra runs, held for tool-call recovery bug `jundot/omlx#6233`; [jundot/omlx/releases](https://github.com/jundot/omlx/releases)). **File:** `config/backends.yaml` (after stable `0.8.6` lands via `scripts/engine_autoupdate.py`).
2. **trial — Ollama `0.40.x` `/v1/audio/speech` (Gradium Phonon) & Open WebUI `v0.14.0` programmable automations:** Ollama 0.40 added a native OpenAI-compatible `/v1/audio/speech` endpoint running Gradium's Phonon faster than real-time on Apple Silicon ([ollama.com](https://ollama.com)), worth benchmarking as a zero-extra-daemon TTS fallback against `mlx-speech` (`:8918`). Open WebUI `v0.14.0` (2026-12-07, already pinned in `Dockerfile.openwebui:8`) introduced programmable pre-model Python automations, team sharing, and renamed `/api/v1/system_model` + `/api/v1/runs` endpoints + `async def` tool-method requirements ([open-webui/open-webui/releases](https://github.com/open-webui/open-webui/releases)) — verify `openwebui_init.py` and workspace functions against those breaking changes.
3. **already current (keep) — MCP 2.0 (`2026-07-28` stateless spec) & MLX `0.32/0.33`:** Portal already requires `mcp>=2.0.0` (`pyproject.toml:52`) and `mlx>=0.32.2` (`pyproject.toml:151`); note two IDE stdio entries (`fetch` and `git`, `config/portal.yaml:382,399`) still pass `--with mcp<2.0.0` and should be re-checked as upstream stdio servers cut over to SDK 2.0. No new external MCP server replaces an existing Portal fleet server (Portal's `data_mcp.py` already wraps DuckDB with workspace isolation, making `mcp-server-motherduck` redundant; see New Module Candidates for net-new servers like `GhidraMCP`, `ha-mcp`, and `obsidian-blade-mcp`).
4. **ignore — `mlx-lm` for Qwen4 MoE / `llama.cpp` daily builds / `Splash 1.8.0`:** `(worse)` `mlx-lm` Qwen4 PRs `#2140`/`#2141` remain open while oMLX 0.8.5 already runs Qwen4 with MTP and PLE SSD offload; `llama.cpp` tracks automatically via Ollama releases; Splash would duplicate oMLX as a third engine. File: inert.

---

### 16. Models (general / reasoning / vision ≤64 GB)

**Incumbent:** Seated production fleet (`config/backends.yaml`, `docs/research/LANDSCAPE_20261205.md:11-23`): `Qwen4-35B-A3B-oQ4e-mtp` (hunt, Ollama GGUF fallback), `Qwen3.8-27B-oQ4e-mtp` (`auto-coding`), `Laguna-XS-2.1-4bit`, `Qwen3.6-35B-A3B` (`general-fast`/`general-deep`/compliance), `NVIDIA-Nemotron-3.5-Lightning-30B-A3B` (`auto-daily`), `K2-Horizon-MoVA-36B` (`auto-reasoning`), `gemma-4-E4B-it-OBLITERATED` (router), `granite4.1:{8b,30b}`, `Inkling-2-Mini-oQ4e-mtp`, `Qwen3.5-9B-oQ4e-mtp`, `gemma-4-12B-it-oQ4e-mtp`.

**Sources checked (all 14 named HF orgs):**
- [Qwen](https://huggingface.co/Qwen), [google](https://huggingface.co/google), [meta-llama](https://huggingface.co/meta-llama), [mistralai](https://huggingface.co/mistralai), [deepseek-ai](https://huggingface.co/deepseek-ai), [zai-org](https://huggingface.co/zai-org), [moonshotai](https://huggingface.co/moonshotai), [MiniMaxAI](https://huggingface.co/MiniMaxAI), [ibm-granite](https://huggingface.co/ibm-granite), [microsoft](https://huggingface.co/microsoft), [nvidia](https://huggingface.co/nvidia), [thinkingmachines](https://huggingface.co/thinkingmachines), [allenai](https://huggingface.co/allenai), [CohereLabs](https://huggingface.co/CohereLabs).

**Ranked shortlist:**
1. **trial — Ai2 Molmo 3 (4B & 8B open VLM, 2026-12-03):** Fully open-weight Apache-2.0 vision-language models specializing in **2D/3D spatial understanding, object pointing, grounding, and segmentation**, with day-0 Transformers and Ollama 0.40 support ([huggingface.co/allenai](https://huggingface.co/allenai), [ollama.com](https://ollama.com)). Fits 64 GB arm64 trivially (4B/8B Q4 is ~3–6 GB). Unlike general chat VLMs, Molmo 3's coordinate pointing enables diagram/UI-element grounding in `auto-vision` and browser automation. **Adoption cost:** low — pull Q4 GGUF via Ollama 0.40 or MLX quant and register a bench variant in `config/backends.yaml` / `config/bench_workspaces.yaml`.
2. **trial — IBM Granite 4.2 (reasoning) & Granite Vision 5.0 (late November 2026):** Apache-2.0 updates to IBM's enterprise tool-calling and vision lines ([huggingface.co/ibm-granite](https://huggingface.co/ibm-granite)). Portal seats `granite4.1:8b` and `granite4.1:30b` for tool-heavy and security-eval workspaces (`config/backends.yaml`); Granite 4.2 + Granite Vision 5.0 are direct lineage successors worth an A/B on tool-call reliability and compliance/vision extraction. **Adoption cost:** low — pull Q4 GGUF / MLX quant and run WFE tool-call bench (`config/bench_workspaces.yaml`).
3. **trial — Google MedGemma 2 (E4B & 26B MoE, 2026-12-03):** Built on Gemma 4 under HAI-DEF (permits personal/research local use), native Ollama 0.40 support, multimodal medical text + imaging ([huggingface.co/google](https://huggingface.co/google), [blog.google](https://blog.google)). Fits 64 GB arm64 easily (E4B ~3 GB, 26B MoE Q4 ~15 GB). Not a general seat replacement, but a strong opt-in domain specialist persona. **Adoption cost:** low — optional persona YAML in `config/personas/` + Ollama tag in `config/backends.yaml`.
4. **already seated / tracked (keep) — Qwen4-35B-A3B (2026-12-04), Inkling 2 Mini (2026-11-20), Ripple-65B-Preview (2026-11-04):** Covered in `LANDSCAPE_20261205.md` and `LANDSCAPE_20261210.md`; Qwen4 and Inkling are already seated, Ripple-65B awaits its memory-first gate.
5. **ignore — DeepSeek V4.1-Flash (552B), Mistral Large 4, Mistral Small 4 (119B MoE), Kimi K3.1 Pro, GLM-5.3 Prime, MiniMax M3.1 Flash (cluster tiers):** `(no-64gb-arm64)` 4-bit weights exceed the 50 GB M4 Pro 64 GB unified-memory ceiling in `KNOWN_LIMITATIONS.md` (DeepSeek V4.1-Flash smallest GGUF is 72+ GB; Mistral Small 4 119B at Q4 is ~65+ GB before KV). File: inert.
6. **ignore — Ai2 Olmicro (275M–2.7B, 2026-11-30), Meta Llama 4 / Microsoft Phi-4 / Cohere:** `(worse)` Olmicro is a base-model training-research suite with no tool-use/chat tuning; Phi-4-Reasoning-Vision-15B was pre-window (March 2026); no new 90-day Llama 4 or Cohere ≤64 GB open weight outperformed seated Qwen4-35B-A3B / Qwen3.8-27B / Gemma 4 on tool-use or coding benchmarks. File: inert.

---

## New Module Candidates (Ranked)

Projects and capabilities with **no current incumbent** in Portal 5 that could add net-new value as a module, MCP server, host job, or pipeline feature.

1. **Headless Binary Decompilation (`Ghidra 12.2` + `GhidraMCP`)**
   - **What it does:** Automated C/Go 1.26 pseudocode decompilation, cross-reference graphs, function emulation, and symbol renaming over MCP.
   - **Why it improves Portal:** `binresearch` (`Dockerfile.binresearch`) currently has only disassemblers/unpackers (`radare2`, `rizin`, `binwalk`, `unblob`), leaving LLMs to read raw assembly instead of decompiled pseudocode.
   - **Integration shape:** Opt-in Docker MCP server (`mcp_fleet`, e.g. `:8951`) mounting `${AI_OUTPUT_DIR}:/workspace` read-only.
   - **Licence:** Apache-2.0 (Ghidra & GhidraMCP).
   - **arm64/local fit:** Native arm64 JDK 25 + headless Ghidra; runs comfortably within 4–8 GB RAM.
   - **Cited URL:** [NationalSecurityAgency/ghidra/releases](https://github.com/NationalSecurityAgency/ghidra/releases), [LaurieWired/GhidraMCP](https://github.com/LaurieWired/GhidraMCP).
   - **Suggested trial:** Run headless Ghidra 12.2 + GhidraMCP on one arm64/x86 ELF and one Go 1.26 binary against `Qwen4-35B-A3B` and compare function-summary accuracy vs `rizin` alone.

2. **Local GRC & Risk Register (`CISO Assistant v4.4.0`)**
   - **What it does:** Full open-source GRC platform (EBIOS RM risk reviews, multi-framework controls including BSI C5:2026 & ISO/IEC 26585:2026, evidence vault) with native MCP write tools and remote MCP evidence upload.
   - **Why it improves Portal:** Portal's `compliance` module excels at regulatory Q&A and OSCAL 1.2.3 export, but has no persistent risk register, remediation workflow, or audit-evidence UI.
   - **Integration shape:** Opt-in Docker Compose profile + MCP server registered in `config/portal.yaml` `mcp_fleet`.
   - **Licence:** MIT / open-source community edition.
   - **arm64/local fit:** Official multi-arch (arm64) Docker images, low RAM (<1 GB).
   - **Cited URL:** [intuitem/ciso-assistant-community/releases](https://github.com/intuitem/ciso-assistant-community/releases).
   - **Suggested trial:** Boot CISO Assistant v4.4.0 in a throwaway compose profile and push one Portal OSCAL assessment + evidence artifact via its MCP upload tool.

3. **Deep-Research Multi-Page Web Crawler (`Crawl4AI v0.9.6` / `Firecrawl Local`)**
   - **What it does:** Crawls multi-page documentation sites and PDFs into clean, structured LLM-ready Markdown with SSRF/context isolation hardening (Crawl4AI v0.9.6) or a local Rust crawler (Firecrawl Local).
   - **Why it improves Portal:** `web_search_mcp` (`SearXNG`) returns snippets and `browser_mcp` (`Obscura`) fetches single interactive pages; neither does structured site-wide Markdown crawling for deep research or offline KB ingest.
   - **Integration shape:** MCP server or tool extension in `portal/modules/research/tools/` writing Markdown to `${AI_OUTPUT_DIR}` for `kb_ingest`.
   - **Licence:** Apache-2.0 (Crawl4AI) / AGPL-3.0 (Firecrawl open-source core).
   - **arm64/local fit:** Native arm64 Python/Rust containers, <2 GB RAM.
   - **Cited URL:** [unclecode/crawl4ai/releases](https://github.com/unclecode/crawl4ai/releases), [firecrawl.dev](https://firecrawl.dev).
   - **Suggested trial:** Crawl one multi-page vendor docs tree into LanceDB via Crawl4AI v0.9.6 and measure chunk cleanliness and SSRF block behavior.

4. **Local Image Upscaling & Restoration (`MFLUX SeedVR2`)**
   - **What it does:** MLX-native diffusion image upscaling/restoration using `mflux-upscale-seedvr2`.
   - **Why it improves Portal:** Portal can generate and edit images (`mflux_mcp.py`), but has no local upscaler for low-res generations or scanned diagrams — and the binary is already installed at `~/.local/bin/mflux-upscale-seedvr2`.
   - **Integration shape:** New tool (`upscale_image`) on existing `mflux` MCP (`:8933`, host-native).
   - **Licence:** MIT (`mflux-community/mflux`).
   - **arm64/local fit:** Pure Apple Silicon MLX, subprocess-per-job.
   - **Cited URL:** [mflux-community/mflux](https://github.com/mflux-community/mflux).
   - **Suggested trial:** Run `mflux-upscale-seedvr2` on a 1024px `flux2-klein` output and measure peak unified memory and wall time.

5. **Personal Knowledge Vault Bridge (`obsidian-blade-mcp` / `mcp-obsidian`)**
   - **What it does:** Gives local agents structured read/search/frontmatter/patch access to a local Obsidian Markdown vault directly on disk (no cloud sync).
   - **Why it improves Portal:** Portal has `wiki` (for repo `docs/`) and `rag` (for uploaded PDFs), but no live bidirectional bridge to an operator's personal Markdown notes vault.
   - **Integration shape:** Opt-in host-native MCP server (`mcp_fleet`) with explicit vault allowlist and confirm-gated writes (matching `git` MCP `:8950`).
   - **Licence:** MIT / open-source.
   - **arm64/local fit:** Pure Python/Node local filesystem process, <100 MB RAM.
   - **Cited URL:** [PyPI obsidian-blade-mcp](https://pypi.org/project/obsidian-blade-mcp/), [mcpservers.org](https://mcpservers.org).
   - **Suggested trial:** Mount a copied test vault read-only and verify frontmatter search + note summarization from `auto-daily`.

6. **Smart Home & Lab Automation (`ha-mcp` / `hass-mcp`)**
   - **What it does:** Exposes 80+ Home Assistant tools (entities, service calls, error logs, YAML automation drafting/debugging) over MCP.
   - **Why it improves Portal:** Portal already bridges Proxmox (`:8927`) and UniFi (`unifi` MCP) for homelab ops; Home Assistant is the natural third local-network control plane (especially paired with Telegram `/jarvis`).
   - **Integration shape:** Opt-in MCP server (`mcp_fleet`) with read-only default and confirm-gated service calls.
   - **Licence:** MIT / Apache-2.0.
   - **arm64/local fit:** Lightweight Python HTTP bridge to local LAN Home Assistant instance.
   - **Cited URL:** [Home Assistant MCP (`hass-mcp`)](https://github.com/voska/hass-mcp).
   - **Suggested trial:** Point read-only at a local Home Assistant instance and verify entity state lookup and log triage via `auto-daily`.

7. **Diagram Rendering & Verification (`Mermaid / PlantUML MCP`)**
   - **What it does:** Renders and syntax-validates Mermaid / PlantUML architecture diagrams locally to SVG/PNG inside `${AI_OUTPUT_DIR}`.
   - **Why it improves Portal:** Security, compliance, and architecture workspaces frequently output Mermaid text that silently fails to render; local rendering validates syntax and produces embeddable PNGs for `.docx`/`.pptx` reports (`document_mcp.py`).
   - **Integration shape:** Lightweight Docker MCP server or tool extension in `portal/modules/documents/tools/document_mcp.py`.
   - **Licence:** MIT.
   - **arm64/local fit:** Native arm64 Node/headless renderer or Kroki local container, <512 MB RAM.
   - **Cited URL:** [mcpservers.org](https://mcpservers.org).
   - **Suggested trial:** Render 5 complex architecture diagrams to PNG and embed one automatically into a `create_word_document` call.

8. **Visual Pointing & GUI Grounding (`Ai2 Molmo 3` + `browser_mcp`)**
   - **What it does:** Returns exact `(x, y)` coordinates and segmentation masks for UI elements, charts, or CAD renders using an open 4B/8B VLM.
   - **Why it improves Portal:** Bridges visual screenshots (from `browser_mcp`, Grafana, or `cad_render_mcp`) to deterministic click/inspection coordinates without brittle DOM selectors.
   - **Integration shape:** Pipeline model seat (`config/backends.yaml`) callable by `browser_mcp` or `auto-vision`.
   - **Licence:** Apache-2.0.
   - **arm64/local fit:** 4B/8B Q4 (~3–6 GB) via Ollama 0.40 or MLX.
   - **Cited URL:** [huggingface.co/allenai](https://huggingface.co/allenai).
   - **Suggested trial:** Pass 5 screenshots from Open WebUI / Proxmox to Molmo 3 8B Q4 and verify click-coordinate accuracy.

---

## Step 5 — What the First Sweep (`LANDSCAPE_20261210.md`) Missed

`LANDSCAPE_20261210.md` (commit `8ff13ca19`) covered the 5-day window `2026-12-06 → 2026-12-10`, plus carried forward `LANDSCAPE_20261205.md` (`2026-10-06 → 2026-12-05`). Below are material items inside its 5-day window (plus immediate pre-window items it explicitly claimed "nothing new" on) that it missed, and the exact source gap to fix in the daily brief generator:

| Missed Item | Release Date | In 5-Day Window (`12-06 → 12-10`)? | Why `LANDSCAPE_20261210.md` Missed It (Source Gap) | Fix for Daily Brief Generator |
| --- | --- | --- | --- | --- |
| **Ideogram 4.6 Dev** (open weights, 9.3B + Qwen3-VL-8B, FP8/NF4/MLX) | 2026-12-09 | **Yes** | Checked only `docs.bfl.ml/release-notes` and `dgrauet/ltx-2-mlx` for all of image/video/audio; never checked Hugging Face trending/new-models or `ideogram-ai` org or `mflux-community/mflux`. | Require HF org & trending sweep across `ideogram-ai`, `mflux-community`, `Qwen`, `HiDream-ai`, `Artificial Analysis Image Arena`. |
| **Obscura `v0.2.8`** (Canvas2D + dependency security patches) | 2026-12 (early Dec) | **Yes** (or immediate edge) | `LANDSCAPE_20261210.md` had zero row or check for `research` / `browser` (`h4ckf0r0day/obscura`, `deploy/browser-mcp/Dockerfile:15`). | Add every pinned upstream repo in `Dockerfiles` (including `h4ckf0r0day/obscura`) to the automated release-check list. |
| **`mlx-audio` `v0.6.10`** (and `0.6.x` Ming 3.0 / Maya-2 / Nemotron ASR) | Early Dec 2026 | **Yes** | Dismissed speech/ASR with "No ACE-Step or Parakeet release in this window was opened" without checking `github.com/Blaizzy/mlx-audio/releases`. | Add `Blaizzy/mlx-audio` GitHub releases & PyPI to the daily audio/speech check. |
| **Open WebUI `v0.14.0` breaking API/tool changes** (`/api/v1/system_model`, `/api/v1/runs`, `async def` tool methods) | 2026-12-07 | **Yes** | Noted `v0.14.0` was already pinned in `Dockerfile.openwebui:8` and immediately marked "Ignore", without reading the breaking-change bullets that affect `openwebui_init.py` and workspace functions. | Require breaking-change extraction on already-pinned major/minor bumps (OWUI, Docling, DuckDB, MCP SDK). |
| **`text-to-cad` `v0.11.22` (DFM checks)** & **CISO Assistant `v4.4.0`** (remote MCP evidence upload, ISO/IEC 26585:2026) | 2026-12-05 / early Dec | **Yes / Boundary** | Compliance and CAD were either skipped or given a single line checking only OSCAL 1.2.3 and NERC dates; no GRC or CAD GitHub releases were queried. | Enforce a mandatory 16-area coverage table in every sweep — no area may be collapsed into a single multi-domain "ignore" sentence. |
| **Immediate pre-window blind spots missed by BOTH `12-05` and `12-10`:** IBM **Granite Docling V2** (`2026-11-30`), **Molmo 3** (`2026-12-03`), **MedGemma 2** (`2026-12-03`), **MITRE ATT&CK v20** (`2026-10-13`), **DuckDB 2.0.1 LTS** (`2026-11-20`), **YARA-X v1.25.0** (`2026-11`), **Ghidra 12.2** (`2026-10-22`), **Voxtral 3** (`2026-10-20`), **Nemotron 3.5 Transcribe** (`2026-10-28`) | Oct–Dec 3, 2026 | Pre-window for `12-10`, **inside** `12-05`'s 60-day window | `12-05` focused almost exclusively on LLM seats + oMLX/Ollama, leaving non-LLM modules unsearched; `12-10` assumed `12-05` had already covered them. | Run a monthly/quarterly full-16-area coverage-audited sweep (like this v2 pass) alongside the 5-day delta brief, and never let a short sweep inherit "nothing new" from an unaudited prior sweep. |
