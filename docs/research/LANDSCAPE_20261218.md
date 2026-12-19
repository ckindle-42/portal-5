# Landscape refresh — 2026-12-18

Coverage-first sweep of the Portal platform against current product direction. Pages and APIs were fetched on **2026-12-18**. Nothing here was installed, downloaded, loaded, or run as a trial. Vendor and arena numbers are cited as publisher figures, not as Portal results.

Lane HEAD at write time: `ad91b5db97367166323ecf8b1591506d4bb6ef40`. Newest prior dated landscape note: `docs/research/LANDSCAPE_SECOND_PASS_20261210_v2-flash.md`. The 12-10 release facts were re-checked; several moved (Cognee 1.6.11 → 1.6.17, MFLUX 0.24.0 → 0.25.0, Graphiti 1.0rc → 1.0.1, mlx-audio → 0.6.12, Ollama → 0.40.24, oMLX → 0.8.7).

**Direction filter (12-13):** security is a small model-led casefile; compliance is a verified corpus plus a working assistant (`docs/reviews/backlog_triage_20261213.md` in the orchestrate checkout; `docs/research/DECISION_SECURITY_ARCHITECTURE_20261211.md`; `docs/security/REASSESSMENT_codex_20261217.md`). No new security architecture outside casefile. No compliance seat or corpus change. No route, model, or seat recommendation without a measured Portal receipt. A trial suggestion is a follow-up candidate, not an install instruction.

**Already on the backlog — linked, not re-proposed:**

| Item | Backlog id | Status |
| --- | --- | --- |
| harrier-oss embedder A/B vs `:8946` | `gen-research-shortlist-portal-5-83d5a929` | pending |
| Docling vs MinerU A/B | `gen-research-shortlist-portal-5-baf1750c` | approved |
| Parakeet segmented vs whole-file | `gen-research-shortlist-portal-5-bb1b35d7` | pending |
| OSCAL Assessment Plan gap | `gen-limitations-portal-5-da5e2a9f` / `KNOWN_LIMITATIONS.md` `P5-COMP-OSCAL-AP-001` | pending |
| OCR scanned-PDF proof while `ocr.enabled` stays false | `live-owed-proofs` | approved |
| Sec-ACE trial | `live-sec-ace-trial` | approved |
| Ripple trial | `live-ripple-trial` | approved |
| Parakeet STT WARN listen + `kb_search` follow-up | `live-cycle2-proofs` | approved |

The 12-14 rewritten screens for Cognee (`7caa759e`), FIBO/MOSS/Krea (`f1341efb`), and Molmo 3 (`6ff7e916`) never produced notes and are absent from the current `backlog.jsonl`. This note supplies those three verdicts.

## Live inventory snapshot (read-only, 2026-12-18)

Lane worktree HEAD is `ad91b5db9`. The live Pipeline reports a different build:

```text
curl -sS http://127.0.0.1:9099/health
{"status":"ok","version":"dev","build_sha":"5543dd446909822ea9d27f127da603d539d66a1b","build_dirty":0,"backends_healthy":12,"backends_total":12,"backends_checked":true,"workspaces":53}

curl -sS http://127.0.0.1:11434/api/version
{"version":"0.40.24"}

curl -sS http://127.0.0.1:11434/api/ps
resident: hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M-ctx2k

curl -sS http://127.0.0.1:8085/v1/models/status
HTTP 401 {"error":{"message":"API key required",...}}

uv run portal trace --section engines
Portal trace  head=ad91b5db9
FAIL omlx status  HTTP 401
PASS ollama ps    resident=1  gemma-4-E4B ... ctx2k
WARN seat fit     never_fit=0 over_budget=60 unserved=0
```

`docker ps` showed the stack healthy, including `portal5-open-webui` image `portal5-open-webui:v0.14.3-hardened`. Host `uv tool list` reports `mflux v0.24.0`. Family CLIs present under `~/.local/bin` include `mflux-generate-fibo2`, `mflux-generate-moss-image`, `mflux-generate-krea2`, `mflux-generate-flux3`, `mflux-generate-ming`. Video venv packages: `ltx_core_mlx-0.18.0`, `ltx_pipelines_mlx-0.18.0`. oMLX live version was not readable without a key.

Config hashes before this note (must stay unchanged):

- `config/portal.yaml` `d466297a5c29a87f3faf4e4e24e659739013b1112c66bd121564857ba79a65ca`
- `config/backends.yaml` `0226aa927e0bae1323b6dca25211f523655279918960961c5fb69baad52edde9`
- `config/modules.generated.yaml` `13adf47e26377b4604471905e9b80141471cc5fede840e2bfef4899bdd130e7b`

Enabled modules (`config/portal.yaml:19-68`, `docs/generated/REFERENCE.md:11-36`): cad, coding, compliance, council, data, detection, documents, general, icsot, image, media, music, netforensics, orchestration, research, security, security_redteam, video, vulnintel. Off: eval, extractor_ab, ocr.

## Incumbent inventory

| Area | Incumbent today | file:line |
| --- | --- | --- |
| Image | MFLUX host CLIs; roster `flux2-klein` / `flux3-klein` / `qwen-2.1` / `z-image`; default `flux2-klein` | `portal/modules/media/tools/mflux_mcp.py:9-16,83-109`; admission `flux3-klein` 23.0 GB `_admission.py:45` |
| Video | `ltx-2-mlx`, default pack `ltx-2.5-q4`, Wan2.2-TI2V-5B fallback | `portal/modules/media/tools/video_mlx_mcp.py:61-93` |
| Music | ACE-Step 1.5 `xl-turbo` + `acestep-5Hz-lm-1.7B` | `scripts/proofs/media_screen_catalog.yaml:211-215` |
| Speech TTS | mlx-audio host `:8918`; Higgs v2 clone, Kokoro narration | `pyproject.toml:60`; `config/portal.yaml:688-692` |
| Transcription | mlx-audio STT + Sortformer; faster-whisper fallback; `:8924` | `pyproject.toml:153-165`; `config/portal.yaml:525-533` |
| OCR / documents | Docling lock 2.159.1; Tesseract+PyMuPDF OCR MCP `:8940` (`ocr.enabled: false`) | `uv.lock:1533-1534`; `pyproject.toml:131`; `portal/modules/ocr/tools/ocr_mcp.py:23-24`; `config/portal.yaml:52-53` |
| RAG / embed / rerank | LanceDB lock 0.42.1; EmbeddingGemma 2 `:8946`; Qwen3-VL reranker `:8942` | `uv.lock:2835-2836`; `portal/platform/retrieval/embedding.py:5-8`; `scripts/vl-retrieval-server.py:1-6` |
| Memory | Temporal knowledge graph on LanceDB, `:8920` | `portal/platform/memory/memory_mcp.py:1-14`; `graph_memory.py:32,56` |
| Research / browser | SearXNG `:8088`; research `:8922`; Obscura browser `:8923` (DOM/CSS refs) | `portal/modules/research/tools/browser_mcp.py:1-22,685-695` |
| Vision chat | `auto-vision` on `qwen3-vl:32b-ctx16k` | `config/portal.yaml:2888-2895` |
| Security | Casefile hunt / investigate / scope on review MCP `:8943`; investigator seat Qwen4 | `config/portal.yaml:2997-3018`; `portal/modules/security/tools/review_mcp.py:917-930` |
| Detection | pySigma lock 2.5.0; YARA; Splunk | `uv.lock:5762-5763`; `pyproject.toml:73-81`; `portal/modules/detection/tools/detection_mcp.py:3,37` |
| Vulnintel / MITRE / ICS | NVD / EPSS / KEV / OSV; embedded ATT&CK catalog | `portal/modules/vulnintel/tools/vulnintel_mcp.py:3-5`; `portal/modules/security/tools/mitre_mcp.py` |
| Compliance | OSCAL 1.2.3 export; mapping seat Qwen4 think-off | `portal/modules/compliance/core/oscal_export.py:12`; `config/portal.yaml:3370-3387` |
| Data / CAD | DuckDB lock 2.0.1; CadQuery + build123d | `uv.lock:1700-1701`; `pyproject.toml:84,90-108` |
| Pipeline / engines | oMLX `:8085` + Ollama `:11434`; daily updater; OWUI v0.14.3; Layer-1 classifier gemma-4-E4B | `scripts/engine_autoupdate.py:1-39`; `deploy/portal-5/Dockerfile.openwebui:8`; `portal/platform/inference/router/routing.py:385` |
| Coding | sandbox `:8914`; Context7 pin `@upstash/context7-mcp@4.9.9` | `config/portal.yaml:469-475,651-658` |

175 commits landed on this HEAD since 2026-12-13 (`git rev-list --count --since=2026-12-13 HEAD`). Splash, blue-triage, and Wazuh are gone (`ad91b5db9`).

## Required verdicts

These three screens replace the unwritten 12-14 notes. "No current need" is the answer where Portal has no measured gap.

### Cognee versus `:8920` memory — **not now**

**Portal need it would serve:** a second local graph-memory stack, only if `:8920` recall or supersession were failing.

**Incumbent:** `remember` / `recall` / `graph_recall` on a temporal graph in LanceDB at `/Volumes/data01/portal5_lance` (`memory_mcp.py:1-14`, `graph_memory.py:32`). Memory supersession already passed in the 12-08 QAT subset (`docs/reviews/backlog_triage_20261213.md` live-cycle2-proofs rewrite: do not re-run memory supersession).

**Upstream, re-checked 2026-12-18:** Cognee [v1.6.17](https://github.com/topoteretes/cognee/releases/tag/v1.6.17) published 2026-12-18. License [Apache-2.0](https://github.com/topoteretes/cognee/blob/main/LICENSE). [pyproject.toml](https://raw.githubusercontent.com/topoteretes/cognee/main/pyproject.toml) requires Python `>=3.10,<3.15` and `lancedb>=0.39.0,<0.40.0`. Default local embedder is `pplx-embed-v1-0.6b` via fastembed when no embedding settings are set. [README](https://github.com/topoteretes/cognee) documents a no-key CPU path with small local models, and Ollama as an LLM provider.

**Fit constraints:** Portal lock is LanceDB **0.42.1** (`uv.lock:2835-2836`), outside Cognee's `<0.40.0` band. A trial would need an isolated store and an isolated venv; sharing `PORTAL5_LANCE_DIR` would mix two Lance cores. Host Python 3.15 venvs (`KNOWN_LIMITATIONS.md` `P5-PY315-001`) sit outside Cognee's `<3.15` cap; the project `.venv` is 3.13. Default embedder is not EmbeddingGemma 2 (`:8946`).

**Verdict:** **not now.** No measured `:8920` gap. Integration would be a sibling process with its own Lance directory, never a drop-in for `:8920`. Evidence needed before any later trial: a named recall miss on the live memory MCP, then an isolated Cognee 1.6.17 install on Python 3.13 with LanceDB 0.39.x, scored against the same remember/recall set `:8920` already serves.

Graphiti [v1.0.1](https://github.com/getzep/graphiti/releases/tag/v1.0.1) (2026-12-17) is the other local temporal-graph library from catalog row T073. Same verdict: **not now**, same missing measured gap.

### Molmo 3 image grounding — **not now**

**Portal need it would serve:** pointing / segmentation coordinates when a screenshot cannot be clicked from DOM refs.

**Incumbent:** browser clicks use Obscura accessibility refs from `browser_snapshot` (`browser_mcp.py:14-22,685-695`). Image-understanding chat is `auto-vision` on `qwen3-vl:32b-ctx16k` (`config/portal.yaml:2888-2895`). The `:8942` server is embedding + rerank, not a generative pointing model (`scripts/vl-retrieval-server.py:1-6`). Catalog T014 / T019 already named Molmo 3 as a vision/GUI candidate (`docs/research/TRIAL_CATALOG_20261210.md`).

**Upstream, re-checked 2026-12-18:** [allenai/Molmo3-8B](https://huggingface.co/allenai/Molmo3-8B) Apache-2.0, lastModified 2026-12-17. Native Transformers **>=5.26**; Portal lock is transformers **5.27.1** (`uv.lock:7605-7606`), so the floor is already met. Grounding uses separate pointing/segmentation heads, not coordinates written as text. [Ollama molmo3](https://ollama.com/library/molmo3): 4B 4.5 GB / 8B 7.4 GB, 16K context, Text+Image, **Mac only**. The Ollama readme documents image QA. It does not document a pointing API.

**Verdict:** **not now.** No current Portal workflow asks for pixel coordinates. Folding Molmo into `:8942` would break that server's embed/rerank contract. Evidence needed before any later trial: a named browser or UI case where DOM refs fail, then a live pointing check of the HF Transformers path (heads + `post_process_grounding`), because Ollama pointing is unconfirmed.

### FIBO 2, MOSS-Image, and Krea 2 versus `flux3-klein` — **not now**

**Portal need it would serve:** a measured quality or capability gap on the image MCP roster (`mflux_mcp.py:83-109`). Default generation is `flux2-klein` (`mflux_mcp.py:90`); `flux3-klein` is the 16-step edit/generation key (`mflux_mcp.py:107`). Host MFLUX is **0.24.0**; the three candidate CLIs are already on disk and unwired from the MCP roster.

**Upstream, re-checked 2026-12-18:**

| Candidate | Version / path | License | Local fit | Arena (publisher, not Portal) |
| --- | --- | --- | --- | --- |
| FIBO 2 | [briaai/Fibo-2.0-dev](https://huggingface.co/briaai/Fibo-2.0-dev); MFLUX `mflux-generate-fibo2` ([FIBO 2 README](https://raw.githubusercontent.com/mflux-community/mflux/main/src/mflux/models/fibo2/README.md)) | **CC BY-NC 4.0**, gated; commercial use needs a Bria agreement | MLX via MFLUX; JSON captions; `bria-vgl` helper is a separate package | AA open T2I board 2026-12-18: Fibo 2.0 Elo **1036±11** (rank 5) |
| MOSS-Image-SFT | [OpenMOSS-Team/MOSS-Image-SFT](https://huggingface.co/OpenMOSS-Team/MOSS-Image-SFT) lastModified 2026-10-21; MFLUX `mflux-generate-moss-image` | **Apache-2.0** ([card](https://huggingface.co/OpenMOSS-Team/MOSS-Image-SFT), HF API `license:apache-2.0`) | MFLUX README: 4.9B DiT + Qwen3.5-9B encoder, MLX, no PyTorch at run time. Official card quickstart is CUDA/diffusers | Absent from the AA open-weights top 22 fetched 2026-12-18 |
| Krea 2 Turbo | [krea/Krea-2-Turbo](https://huggingface.co/krea/Krea-2-Turbo) card v1.0, 2026-06-22, 12B; MFLUX `mflux-generate-krea2` | **Krea 2 Community License v.1** (2026-06-22): commercial use only if trailing-twelve-month revenue **< $1,000,000**; deployers must implement content filters ([license](https://www.krea.ai/krea-2-licensing)). GitHub `krea-ai/krea-2` LICENSE.md is Apache-2.0 for the **code**, not the weights | MLX via MFLUX; HF repo gated `auto` | Absent from the AA open-weights top 22 fetched 2026-12-18. Vendor README claim of "#1 independent lab" is a publisher claim |

**Incumbent licenses:** FLUX.2 [klein] 4B is Apache-2.0 ([HF card](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B)). FLUX 3 Image Klein is [FLUX Kommunity License v.1.0](https://huggingface.co/black-forest-labs/flux-3-image-klein/blob/main/LICENSE.md): Qualifying User = gross annualized revenue **< US$5,000,000**. AA open T2I 2026-12-18: FLUX 3 Image Klein Elo **1038±11** (rank 3–5), statistically overlapping Fibo 2.0.

MFLUX [0.25.0](https://github.com/mflux-community/mflux/releases/tag/v.0.25.0) (2026-12-18) adds Ideogram 4.6 CLIs and MOSS/FIBO host fixes. Host install is still 0.24.0. That is host-layer currency for the orchestrator, not a roster change.

**Verdict:** **not now** for all three. No measured Portal image-quality gap. Arena Elo is not a Portal receipt. License terms differ: MOSS is Apache-2.0; FIBO 2 is non-commercial; Krea 2 commercial use stops at $1M revenue and requires content filters. Evidence needed before any later screen: the existing media-screen protocol (`scripts/proofs/media_screen_catalog.yaml`) on the live `:8933` path, same prompts as the incumbent, operator look, licenses accepted first. Do not add roster keys from this note.

## Coverage table

Every configured Portal area. "No change found" means the checked primary source did not move the incumbent.

| # | Area | Sources checked 2026-12-18 | Finding | Verdict |
| --- | --- | --- | --- | --- |
| 1 | Image | MFLUX releases + README; AA open T2I board; FIBO 2 / MOSS / Krea 2 / FLUX 3 Klein cards and licenses; BFL release notes | MFLUX 0.25.0 upstream; host 0.24.0. FIBO/MOSS/Krea still unwired. FLUX 3.1 Image remains API-only | **not now** for roster change; host 0.25.0 is orchestrator currency |
| 2 | Video | [ltx-2-mlx latest](https://github.com/dgrauet/ltx-2-mlx/releases/tag/v0.18.0); host venv 0.18.0; BFL notes FLUX 3.1 Video API | Latest still v0.18.0 (2026-10-23). Host matches. FLUX 3.1 Video is API | **no change found** |
| 3 | Music | [ACE-Step-1.5 latest](https://github.com/ACE-Music/ACE-Step-1.5/releases/tag/v0.1.8) | Latest still v0.1.8 (2026-05-18) | **no change found** |
| 4 | Speech TTS | [mlx-audio v0.6.12](https://github.com/Neywa-Labs/mlx-audio/releases/tag/v0.6.12) 2026-12-15; lock 0.6.12 | Lock matches latest. Phonon listing is upstream, not a Portal gap | **no change found** |
| 5 | Transcription | mlx-audio 0.6.12; backlog Parakeet rows | Diarizer swap still waits on `bb1b35d7` / `live-cycle2-proofs` | **link backlog**; no new candidate |
| 6 | OCR / documents | [Docling v2.159.1](https://github.com/docling-project/docling/releases/tag/v2.159.1) 2026-12-16; lock 2.159.1; [PaddleOCR v3.8.0](https://github.com/PaddlePaddle/PaddleOCR/releases/tag/v3.8.0) 2026-12-03; `ocr.enabled: false` | Docling lock matches latest. MinerU A/B and OCR proof already backlogged | **link backlog**; no new candidate |
| 7 | RAG / embed / rerank | LanceDB latest tag v0.42.1; lock 0.42.1; EG2 HF `google/embeddinggemma-2` lastModified 2026-10-28 Apache-2.0; mlx-vlm lock 0.8.5 matching [latest](https://github.com/Neywa-Labs/mlx-vlm/releases/tag/v0.8.5) | Embedder A/B already `83d5a929` | **link backlog**; **no change found** on LanceDB / EG2 card |
| 8 | Memory | Cognee 1.6.17; Graphiti 1.0.1; live `:8920` container healthy | See Cognee verdict | **not now** |
| 9 | Research / browser | SearXNG GitHub releases/tags pages empty; live image `searxng/searxng:latest`; Obscura browser healthy | No dated SearXNG GitHub release to pin against | **no change found** (SearXNG version unconfirmed beyond the running image tag) |
| 10 | Coding / sandbox | Context7 pin in `portal.yaml:658`; sandbox container healthy | No coding-runtime change researched as a named gap | **no change found** |
| 11 | Security / casefile | Casefile tools in `portal.yaml:2997-3011`; reassessment 2026-12-17; Sec-ACE backlog | Direction stays casefile. Follow-through misses are casefile work, not a new architecture | **keep casefile**; Sec-ACE already approved |
| 12 | Detection | [pySigma v2.5.0](https://github.com/SigmaHQ/pySigma/releases/tag/v2.5.0) 2026-12-15; lock 2.5.0 | Lock matches latest | **no change found** |
| 13 | Vulnintel / MITRE / ICS | [ATT&CK updates](https://attack.mitre.org/resources/updates/) still v20 / v20.1 October 2026 | Catalog refresh, if owed, is operator corpus work, not a new module | **no change found** in the current ATT&CK version line |
| 14 | Compliance | [oscal-content v1.6.0](https://github.com/usnistgov/oscal-content/releases/tag/v1.6.0) 2026-10-22; exporter OSCAL 1.2.3; mapping Qwen4 | Corpus/seat change forbidden. OSCAL AP gap already `da5e2a9f` | **link backlog**; **no seat/corpus change** |
| 15 | Data / CAD | [DuckDB v2.0.1](https://github.com/duckdb/duckdb/releases/tag/v2.0.1); lock 2.0.1 | Lock matches latest | **no change found** |
| 16 | Binresearch | [Ghidra 12.2](https://github.com/NationalSecurityAgency/ghidra/releases/tag/Ghidra_12.2_build) | 12-10 note recorded 12.1.4. Installed host Ghidra version was not read this run | **inventory only**; installed version unproven |
| 17 | Pipeline / engines / OWUI | Ollama live 0.40.24 = [latest v0.40.24](https://github.com/ollama/ollama/releases/tag/v0.40.24); oMLX [v0.8.7](https://github.com/jundot/omlx/releases/tag/v0.8.7) 2026-12-18, live version unread (401); OWUI [v0.14.3](https://github.com/open-webui/open-webui/releases/tag/v0.14.3) matches Dockerfile and live image | Engines stay on the daily updater. No seat move | **no change found** on Ollama/OWUI; oMLX live pin **unproven** |
| 18 | Models / seats | `config/backends.yaml` seated roster; live classifier resident | No measured receipt to move a seat | **keep incumbents** |
| 19 | Diagrams / proxmox / netforensics / council / eval | Module flags and fleet ports in `portal.yaml` / REFERENCE | No named gap and no candidate in this brief | **no change found** |
| 20 | Platform jobs | host_jobs `:8918 :8948 :8942 :8946` | EG2 / VL reranker incumbents unchanged | **no change found** |

## New module candidates

No new module is proposed.

A candidate would need a named current Portal gap, a local integration path, a license, and arm64 fit, and it must not already sit on the backlog or a live receipt. This sweep found none that clear that bar:

- Memory challengers (Cognee, Graphiti) have no measured `:8920` gap.
- Molmo 3 pointing has no named DOM-fail case.
- FIBO 2 / MOSS-Image / Krea 2 have no measured image-quality gap; licenses differ from the incumbents.
- Ming-Image-0.2 remains the AA open-weights leader (Elo 1093±12 on 2026-12-18) and `mflux-generate-ming` is already on the host from MFLUX 0.24.0. Catalog T068 already covers Ming wiring. No measured Portal gap; not re-opened here.
- Ideogram 4.6 Dev is now an MFLUX 0.25.0 CLI. `docs/research/IDEOGRAM_46_FIT_20261210.md` records the operator trial override. Host MFLUX is still 0.24.0, so 4.6 is not installed. That remains a host/media follow-up, not a new module.
- Security stays on casefile. Compliance stays on the verified corpus and Qwen4 mapping seat.
- Backlogged measurements (Docling/MinerU, harrier, Parakeet, OCR proof, OSCAL AP, Sec-ACE, Ripple) stay on those rows.

If a later brief opens one of the three required screens, the integration shape is:

| Candidate | Incumbent | Integration shape | License | arm64 / local | Evidence before a trial |
| --- | --- | --- | --- | --- | --- |
| Cognee 1.6.17 | `:8920` graph on LanceDB 0.42.1 | Isolated process + isolated Lance dir; do not share `portal5_lance` | Apache-2.0 | Python `<3.15`; LanceDB `0.39.x` only | Named live recall miss, then isolated remember/recall A/B |
| Molmo 3 | `auto-vision` Qwen3-VL; browser DOM refs | Separate pointing tool; keep `:8942` as embed/rerank | Apache-2.0 | Ollama Mac tags exist; pointing API unconfirmed; HF needs transformers >=5.26 (lock 5.27.1) | Named UI case where refs fail; live pointing receipt |
| FIBO 2 / MOSS / Krea 2 | `flux3-klein` / `flux2-klein` on `:8933` | Existing MFLUX family CLIs; roster keys only after a screen | CC BY-NC 4.0 / Apache-2.0 / Krea Community ($1M + filters) | Host MFLUX 0.24.0 already ships the CLIs | Media-screen protocol on live `:8933`; licenses accepted |

Live proof of any of those rows is an orchestrator handoff. This note does not install them.

## Dated source list (fetched 2026-12-18)

Primary:

- https://github.com/topoteretes/cognee/releases/tag/v1.6.17
- https://raw.githubusercontent.com/topoteretes/cognee/main/pyproject.toml
- https://raw.githubusercontent.com/topoteretes/cognee/main/LICENSE
- https://github.com/topoteretes/cognee
- https://github.com/getzep/graphiti/releases/tag/v1.0.1
- https://huggingface.co/allenai/Molmo3-8B
- https://huggingface.co/api/models/allenai/Molmo3-8B
- https://ollama.com/library/molmo3
- https://github.com/mflux-community/mflux/releases/tag/v.0.25.0
- https://github.com/mflux-community/mflux
- https://raw.githubusercontent.com/mflux-community/mflux/main/src/mflux/models/fibo2/README.md
- https://raw.githubusercontent.com/mflux-community/mflux/main/src/mflux/models/moss_image/README.md
- https://raw.githubusercontent.com/mflux-community/mflux/main/src/mflux/models/krea2/README.md
- https://huggingface.co/briaai/Fibo-2.0-dev
- https://huggingface.co/OpenMOSS-Team/MOSS-Image-SFT
- https://huggingface.co/api/models/OpenMOSS-Team/MOSS-Image-SFT
- https://huggingface.co/krea/Krea-2-Turbo
- https://www.krea.ai/krea-2-licensing
- https://huggingface.co/black-forest-labs/flux-3-image-klein
- https://huggingface.co/black-forest-labs/flux-3-image-klein/blob/main/LICENSE.md
- https://huggingface.co/black-forest-labs/FLUX.2-klein-4B
- https://artificialanalysis.ai/image/leaderboard/text-to-image/open-weights
- https://docs.bfl.ml/release-notes
- https://github.com/dgrauet/ltx-2-mlx/releases/tag/v0.18.0
- https://github.com/ACE-Music/ACE-Step-1.5/releases/tag/v0.1.8
- https://github.com/Neywa-Labs/mlx-audio/releases/tag/v0.6.12
- https://github.com/Neywa-Labs/mlx-vlm/releases/tag/v0.8.5
- https://github.com/docling-project/docling/releases/tag/v2.159.1
- https://github.com/PaddlePaddle/PaddleOCR/releases/tag/v3.8.0
- https://github.com/lancedb/lancedb/releases/tag/v0.42.1
- https://huggingface.co/api/models/google/embeddinggemma-2
- https://github.com/SigmaHQ/pySigma/releases/tag/v2.5.0
- https://attack.mitre.org/resources/updates/
- https://github.com/usnistgov/oscal-content/releases/tag/v1.6.0
- https://github.com/duckdb/duckdb/releases/tag/v2.0.1
- https://github.com/NationalSecurityAgency/ghidra/releases/tag/Ghidra_12.2_build
- https://github.com/ollama/ollama/releases/tag/v0.40.24
- https://github.com/jundot/omlx/releases/tag/v0.8.7
- https://github.com/open-webui/open-webui/releases/tag/v0.14.3
- https://github.com/searxng/searxng/releases (no GitHub releases)

Repo / live reads: `config/portal.yaml`, `config/backends.yaml`, `docs/generated/REFERENCE.md`, files cited in the inventory table, `KNOWN_LIMITATIONS.md`, orchestrate `backlog.jsonl` and `docs/reviews/backlog_triage_20261213.md` / `20261214.md`, live Pipeline `/health`, Ollama `/api/version` and `/api/ps`, `docker ps`, `uv run portal trace --section engines`, host `uv tool list` / MFLUX CLIs / ltx venv dist-info.

## What this note does not change

Every enabled module, model, seat, route, configuration, and live service stays as it is. `config/portal.yaml` and `config/backends.yaml` were not edited. No tests were added. No model was loaded.
