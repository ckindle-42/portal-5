# MCP image size — 2026-12-18

How Portal’s container images should be built so they stay small and fit for purpose. Measurements are from the live Docker daemon and the live checkout on 2026-12-18/19, during the serial rebuild of `364e8e3c`. Nothing was built, pulled, pruned, or restarted for this note. Lane HEAD at write time: `364e8e3cbb3ab9f6c6a7205a002759bc561237ab`.

The brief’s ~7.7 GB figure is the compressed size `docker images` reported for the twelve shared MCP tags while that rebuild was still unpacking. After unpack, the same tags report **24.9 GB** uncompressed. Both numbers are real; they measure different things. Layer costs below are `docker history` sizes.

## What was measured

Host: `uname -m` → `arm64`. Images: `docker image inspect …Architecture` → `arm64`.

```text
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}} {{.Size}} {{.CreatedAt}}'
portal-5-mcp-documents:latest 68aca32c1d3a 24.9GB 2026-12-18 23:46:12 -0600 CST
portal-5-mcp-cad-render:latest 7cb1f31b16d4 12.6GB 2026-12-18 23:59:32 -0600 CST
portal-5-portal-pipeline:latest e45e94a1208e 410MB 2026-12-18 23:41:55 -0600 CST
portal-5-browser-mcp:latest e89a3fac2f7e 989MB 2026-12-18 23:57:12 -0600 CST
portal5-open-webui:v0.14.3-hardened 9d5935c67d95 6.58GB 2026-12-18 18:17:47 -0600 CST

docker image inspect portal-5-mcp-documents:latest --format 'Size={{.Size}} Arch={{.Architecture}} Rev={{index .Config.Labels "org.opencontainers.image.revision"}}'
Size=24906358894 Arch=arm64 Rev=364e8e3cbb3ab9f6c6a7205a002759bc561237ab
```

The twelve tags built from `Dockerfile.mcp` (`deploy/portal-5/docker-compose.yml:415-418,442-445,482-485,561-564,617-620,650-653,684-687,740-743,776-780,832-835,861-864,891-894`) all inspect at 24 906 358 888–24 906 358 896 bytes. `docker system df -v` reports SHARED SIZE 24.91GB and UNIQUE SIZE ~20 kB for each of those tags. A RootFS compare of the twelve inspect payloads found identical layer lists (`all_mcp_same_rootfs True`). After the serial rebuild, the daemon holds one copy of that stack.

`docker history --no-trunc --human=false portal-5-mcp-documents:latest` layer sizes sum to 17 178 365 952 bytes. Inspect Size minus that sum is 7 727 992 942 bytes, which matches the brief’s 7.7 GB compressed figure. This note uses history for per-layer cost and inspect/`docker images` for the unpacked tag size. The arithmetic identity is reported; Docker’s accounting of the 7.73 GB remainder was not independently documented here.

CAD inspect Size=12572028592 (12.6 GB). Pipeline 410368611. Browser 988848553. Open WebUI 6578915069.

## Where the shared MCP image goes

`Dockerfile.mcp` starts from `python:3.14.11-slim` (`Dockerfile.mcp:3`). History of `portal-5-mcp-documents:latest` (`docker history portal-5-mcp-documents:latest`):

| Layer | History size | Bytes (`--human=false`) | Dockerfile |
| --- | ---: | ---: | --- |
| Debian arm64 base | 110 MB | 109871104 | base image |
| Python 3.14.11 install | 46.3 MB | 46256128 | base image |
| `apt-get` ffmpeg, espeak-ng, libgl, ssh, … | 468 MB | 468123648 | `Dockerfile.mcp:14-24` |
| docker CLI copy | 32.5 MB | 32481280 | `Dockerfile.mcp:8-9` |
| pip core / mcp / docs | 28.6+48.9+30.4+71.5 MB | | `Dockerfile.mcp:27-48` |
| **audio pip** (faster-whisper, kokoro-onnx, pyannote.audio) | **6.88 GB** | **6877519872** | `Dockerfile.mcp:52-58` |
| **Docling + LanceDB pip** | **926 MB** | **926314496** | `Dockerfile.mcp:64-69` |
| **Docling model prefetch** | **1.44 GB** | **1442013184** | `Dockerfile.mcp:75-77` |
| **`COPY portal/modules/`** | **3.52 GB** | **3517591552** | `Dockerfile.mcp:94` |
| **`chown -R portal:portal /app`** | **3.54 GB** | **3536158720** | `Dockerfile.mcp:105-107` |
| `COPY portal/platform/` | 14.2 MB | 14200832 | `Dockerfile.mcp:93` |
| `COPY config/` | 3.93 MB | 3932160 | `Dockerfile.mcp:99` |

The 6.88 GB audio layer is CUDA PyTorch, not the ASR packages. Inside `portal5-mcp-documents` (`docker exec portal5-mcp-documents du -sm …`):

```text
7626  /usr/local/lib/python3.14/site-packages
3511  .../site-packages/nvidia
1125  .../site-packages/torch
919   .../site-packages/triton
35    .../site-packages/cuda
5     .../site-packages/pyannote
2     .../site-packages/faster_whisper
3     .../site-packages/ctranslate2
1     .../site-packages/kokoro_onnx
64    .../site-packages/onnxruntime
3369  /app/portal
1374  /root/.cache/docling
```

Installed versions (`importlib.metadata`): torch 2.16.0, reported at runtime as `2.16.0+cu132` with `torch.version.cuda == 13.2` and `torch.cuda.is_available() == False`; pyannote.audio 4.2.0; faster-whisper 1.2.1; kokoro-onnx 0.4.7; onnxruntime 1.32.0; docling 2.159.1; transformers 5.27.1; nvidia-cublas 13.4.3.11; triton 3.9.0. The same `/app/portal` 3369 MB and site-packages 7626 MB were measured in memory, rag, whisper, tts, research, security, sandbox, proxmox, binresearch, telegram, and slack.

`uv.lock` records why a plain `pip install` of torch on Linux pulls CUDA: torch 2.16.0 depends on `nvidia-cublas`, `nvidia-cudnn-cu13`, `triton`, and the rest of the CUDA stack when `sys_platform == 'linux'` (`uv.lock:7499-7518`). The manylinux aarch64 wheel in that lock entry is 490769625 bytes (`uv.lock:7523`). PyPI’s linux-aarch64 torch is the CUDA build; the CPU wheel is on `https://download.pytorch.org/whl/cpu` (sources below). Open WebUI’s Dockerfile already installs CPU torchaudio from that index (`deploy/portal-5/Dockerfile.openwebui:49-50`).

### The 3.52 GB `COPY portal/modules/` is live checkout state

There is no dockerignore file in this repository (`Glob **/.dockerignore` returned none). Docker therefore copies gitignored files that sit in the live checkout used as compose context (`deploy/portal-5/docker-compose.yml:416-417` `context: ../..`).

```text
du -sh /Users/chris/projects/portal-5/portal/modules
3.3G
du -sh .../portal/modules/security .../compliance
2.4G  security
918M  compliance
du -sh .../security/core/results/captures
2.3G
du -sh .../compliance/data/private .../compliance_store.db
713M  private
163M  compliance_store.db

du -sh /Users/chris/projects/portal-5-mcp-image-size-1218/portal/modules
11M
git ls-files portal/modules | xargs du -ch → 11M total
```

`.gitignore` already excludes `portal/modules/security/core/results/captures/` (`.gitignore:87-89`) and the compliance store, private tree, and CIP PDFs (`.gitignore:137-156`). The worktree that holds only tracked files is 11 MB; the live checkout that the rebuild actually copies is 3.3 GB. History’s 3.52 GB COPY matches that live tree, not git.

`chown -R` then writes a second copy of `/app` into a new layer (`Dockerfile.mcp:107`), which is why history shows 3.54 GB immediately after the COPY. Docker documents `COPY --chown` as the way to set ownership on the copy itself ([Dockerfile COPY --chown](https://docs.docker.com/reference/dockerfile/#copy), fetched 2026-12-19).

CAD repeats the same COPY and chown (`Dockerfile.cad:70,74-76`): history 3.52 GB + 3.54 GB on top of a 1.70 GB CAD pip layer and the OpenSCAD base. CAD’s venv is 1719 MB, of which vtkmodules is 566 MB (`docker exec portal5-mcp-cad-render du`).

Pipeline copies only `portal/platform/` and persona prompts (`Dockerfile.pipeline:28-33`); its `chown` layer is 18.2 MB. That is the existing split `CLAUDE.md` rule 9 requires.

## Which services use which layers

Every `Dockerfile.mcp` service currently **contains** every layer. Runtime use is narrower.

| Service | Port | What the code actually imports / execs | Heavy layers it needs |
| --- | --- | --- | --- |
| documents | 8913 | `document_mcp.py` uses mcp, starlette, document libs; no docling/torch | apt fonts/magic; not CUDA torch |
| tts | 8916 | proxies host mlx-speech; kokoro-onnx local backend removed (`tts_mcp.py:3-8`). Health: `"backend":"proxy:mlx-speech"` | none of the audio stack |
| whisper | 8915 | host MLX first; in-Docker `faster_whisper` fallback (`whisper_mcp.py:47-50,169`). Diarization retired pyannote (`whisper_mcp.py:263-266`) | faster-whisper / onnxruntime / ctranslate2; not pyannote |
| sandbox | 8914 | docker CLI to DinD (`Dockerfile.mcp:7-8`; compose `DOCKER_HOST=tcp://dind:2375` at `docker-compose.yml:580`) | docker CLI |
| binresearch | 8930 | MCP wrapper; tools run in `portal5-binresearch` (`docs/generated/REFERENCE.md:210`) | shared MCP wrapper only |
| proxmox | 8927 | `ssh` (`Dockerfile.mcp:12-13`) | openssh-client |
| security | 8919 | `import torch` and transformers CIRCL model (`security_mcp.py:48,98`) | torch + transformers; HF cache is a bind mount (`docker-compose.yml:695-698`) |
| memory | 8920 | `import lancedb` (`portal/platform/memory/memory_mcp.py:22`) | lancedb / pyarrow |
| rag | 8921 | LanceDB + Docling (`rag_mcp.py:103`; `portal/platform/retrieval/store.py:17`) | Docling, models, lancedb, torch via Docling |
| research | 8922 | HTTP search | core MCP stack |
| telegram / slack | — | channel bots (`Dockerfile.mcp:81-83`) | python-telegram-bot / slack-bolt |
| cad-render | 8926 | separate `Dockerfile.cad` | OpenSCAD, OCP, VTK; also bakes `/app/portal` 3369 MB |

Compliance MCP is a host process (`docs/generated/REFERENCE.md:214`; live `curl http://127.0.0.1:8937/health` → `compliance-mcp`). Its default store path is `portal/modules/compliance/data/compliance_store.db` (`portal/modules/compliance/core/repository.py:51-52`). Baking that 163 MB file and the 713 MB private tree into every Docker MCP image does not serve the host process.

Security captures under `results/captures/` are written by the SIEM capture store (`portal/modules/security/core/siem/capture_store.py:5,196`), which is host-side investigator state, not the Docker `security_mcp` classifier.

`KNOWN_LIMITATIONS.md` `P5-PY315-001` holds `Dockerfile.mcp` on Python 3.14.11 because onnxruntime 1.32.0 had no cp315 Linux arm64 wheel (`KNOWN_LIMITATIONS.md:71`). PyPI JSON for onnxruntime 1.32.0, fetched 2026-12-19, lists `cp314-manylinux_2_28_aarch64` and still no cp315 aarch64 wheel ([PyPI onnxruntime](https://pypi.org/pypi/onnxruntime/json)). Pipeline and browser already use `python:3.15.3-slim` (`Dockerfile.pipeline:1`; `deploy/browser-mcp/Dockerfile:26`).

Serial rebuild is already in tree: `_build_images_serially` (`scripts/lib/services.sh:1018-1035`) and `scripts/weekly_rebuild.py:132-153`. Those comments still say the shared base is ~8 GB; current unpacked size is 24.9 GB.

Live health GETs on 2026-12-19 after the rebuild, all `status: ok`: 8913 documents, 8914 sandbox, 8915 whisper, 8916 tts (`proxy:mlx-speech`), 8919 security, 8920 memory, 8921 rag, 8922 research, 8926 cad-render, 8927 proxmox, 8930 binresearch, 9099 pipeline `build_sha` `364e8e3c…`.

## Outward research

Comparable arm64 Python services keep a glibc slim runtime, copy only the files the process needs, install CPU wheels when the box has no NVIDIA GPU, and treat a tiny distroless base as a security choice rather than a substitute for dropping CUDA libraries.

1. **Docker build best practices** (docs.docker.com, fetched 2026-12-19): use a `.dockerignore`; do not install unnecessary packages; prefer a minimal trusted base; rebuild often with `--pull`. Multi-stage builds drop compilers from the runtime image. [Building best practices](https://docs.docker.com/build/building/best-practices/). A `.dockerignore` removes matching context files before they are sent to the builder ([Build context](https://docs.docker.com/build/concepts/context/#dockerignore-files)).

2. **Official `python` image**, Docker Hub, fetched 2026-12-19: `arm64v8` is a supported architecture; `3.14.11-slim` and `3.15.3-slim` are current slim tags; alpine is smaller but uses musl and “software will often run into issues.” [python Official Image](https://hub.docker.com/_/python).

3. **Alpine / musl.** PEP 656 (created 2021-03-17, Final) defines `musllinux_*` wheels because manylinux glibc wheels do not run on musl ([PEP 656](https://peps.python.org/pep-0656/)). PythonSpeed, last updated 2026-01-30, still advises against Alpine for Python images when packages lack musl wheels: builds compile from source, images can grow, and runtime bugs show up. The 2026 update notes musl wheels are more common, including NumPy/Pandas, but not universal ([Using Alpine can make Python Docker builds 50× slower](https://pythonspeed.com/articles/alpine-docker-python/)). Portal’s image already has manylinux aarch64 wheels for torch, onnxruntime, and CAD; an Alpine move would re-solve that set.

4. **PyTorch on linux aarch64.** PyTorch blog, 2026-05-18: starting with PyTorch 2.11.0, default `pip install torch` on aarch64 Linux pulls a CUDA wheel from PyPI ([vLLM and PyTorch on aarch64](https://pytorch.org/blog/vllm-and-pytorch-work-together-to-improve-the-developer-experience-on-aarch64/)). pytorch/test-infra commit `fb29301`, 2026-12-16: “PyPI’s linux-aarch64 torch is the stable-CUDA (cu132) build”; CPU `+cpu` wheels install from `download.pytorch.org/whl/cpu` ([commit fb29301](https://github.com/pytorch/test-infra/commit/fb2930132900665f7452b0243a9731db43bcfd05)). Arm Learning Paths, last updated 2026-06-22, install CPU torch on Arm Linux with `--index-url https://download.pytorch.org/whl/cpu` ([PyTorch install guide](https://learn.arm.com/install-guides/pytorch/)). pytorch.org Get Started, fetched 2026-12-19, documents the Linux CPU selector and that page’s copyright year 2026 ([Get Started Locally](https://pytorch.org/get-started/locally/)). Live proof in this image: `torch 2.16.0+cu132`, CUDA unavailable.

5. **uv in Docker**, Astral docs, page dated 2026-12-17: keep `.venv` out of the context; install deps in a cached layer; multi-stage copy of the venv; published images include `python3.14-slim-trixie` and `python3.15-slim-trixie` ([Using uv in Docker](https://docs.astral.sh/uv/guides/integration/docker/)). uv speeds installs; it does not remove CUDA torch or baked checkout stores. `Dockerfile.mcp` currently `pip install`s floating floors and does not copy `uv.lock`.

6. **Distroless Python**, GoogleContainerTools/distroless README, fetched 2026-12-19: `gcr.io/distroless/python3-debian13` publishes `amd64` and `arm64`; no shell or package manager; runtime copies artifacts from a builder stage ([distroless README](https://github.com/GoogleContainerTools/distroless/blob/main/README.md)). A 2026-10-15 arm64 measurement of a Flask app put `python:3.14-slim-trixie` at 49.8 MB compressed / 166.2 MB on disk versus distroless Python at 28.4 / 93.4 MB ([Wolfi vs Alpine vs distroless](https://jacar.es/en/wolfi-vs-alpine-vs-distroless-docker-base-images-measured/), measured 2026-09-30). That delta is tens of megabytes. Portal’s shared MCP image is tens of gigabytes.

7. **Chainguard Python**, images.chainguard.dev, fetched 2026-12-19: `cgr.dev/chainguard/python` tags list `x86_64 + arm64`; `latest` 26.98 MB compressed; `3.14.11` 25.99 MB; distroless runtime has no shell ([python versions](https://images.chainguard.dev/directory/image/python/versions)). Same conclusion as distroless: the base is not where Portal’s 24.9 GB lives. Chainguard’s public `:latest` / `:latest-dev` split also changes patching and debug workflow.

## Options

Sizes below are reasoned from the measurements above. No trial image was built.

### A. Leave as is

Keep `python:3.14.11-slim`, one shared `Dockerfile.mcp`, serial rebuild. **Keep.**

- Size: 24.9 GB unpacked / ~7.7 GB compressed per tag; one shared copy on disk after serial build (`docker system df -v` UNIQUE ~20 kB).
- Shared-layer reuse: already maximal — twelve tags, one RootFS.
- Rebuild time: serial, cache-friendly; weekly rebuild prunes builder cache then `--pull` (`weekly_rebuild.py:132-153`).
- Security patching: one Dockerfile, one sweep hint (`scripts/security_sweep.py:776`).
- arm64: official `python` slim publishes arm64v8 ([Docker Hub python](https://hub.docker.com/_/python), 2026-12-19). Live inspect Architecture=arm64.
- Debugging: slim has a shell, apt, curl.
- Upkeep: lowest. Cost: every rebuild still copies 3.3 GB of live stores, duplicates them with `chown -R`, and installs CUDA torch that `torch.cuda.is_available()` reports unused. Disk spike is fixed; size is not. Operator stores and the compliance private tree ride inside the image.

### B. dockerignore of gitignored live stores, then `COPY --chown`

**Change** the build context and the ownership step. Smallest first step.

- Size: drop ~3.3 GB COPY plus ~3.5 GB chown duplicate from MCP **and** CAD. Exact post-build inspect size needs a trial build (orchestrator).
- Shared-layer reuse: unchanged if all twelve still share one Dockerfile.
- Rebuild: smaller context, less to chown.
- Patching: unchanged.
- arm64: no wheel change.
- Debugging: unchanged.
- Upkeep: one ignore file mirroring `.gitignore` live-store paths, plus `COPY --chown=portal:portal`. Breakage: a Docker MCP that read baked `compliance_store.db` or `results/captures/` from `/app/portal/modules/...` would stop seeing host files. Host compliance already reads the checkout (`repository.py:51-52`). Tracked catalog JSON under `compliance/data/` (for example `nerc_cip_register.json`, `crosswalk.json`) must stay in the context if any image process reads them; the ignore list should name the gitignored stores, not the whole `data/` directory.

### C. CPU torch from the PyTorch CPU index; drop unused pyannote and kokoro-onnx

**Change** the pip layers. Keep slim and the shared image.

- Size: nvidia 3511 MB + triton 919 MB + cuda 35 MB are the bulk of the 6.88 GB audio layer; torch itself is 1125 MB and would remain in a CPU build, smaller than the CUDA wheel set. pyannote (5 MB) and kokoro-onnx (1 MB) are not the size; they are why the audio layer exists as written (`Dockerfile.mcp:50-58`). Docling and `security_mcp` still need torch (`rag_mcp.py:103`; `security_mcp.py:98`). CPU torch must be installed **before** those packages, or pip will pull the PyPI CUDA wheel again (`uv.lock:7503-7518`; PyTorch blog 2026-05-18).
- Shared-layer reuse: still one image.
- Rebuild: shorter download once CUDA wheels leave.
- Patching: fewer NVIDIA packages in the sweep.
- arm64: CPU wheels published for linux aarch64 on the PyTorch CPU index (test-infra 2026-12-16; Arm guide 2026-06-22).
- Debugging: unchanged.
- Upkeep: pin the CPU index in `Dockerfile.mcp` the way Open WebUI already pins CPU torchaudio. Breakage: whisper fallback must still import faster-whisper/onnxruntime (`whisper_mcp.py:169`); TTS must still proxy `:8918` (`tts_mcp.py:5-8`); security classify must still `import torch` on CPU; RAG Docling must still convert. Non-Apple-Silicon whisper fallback is the remaining in-Docker ASR path (`whisper_mcp.py:47-50`).

### D. Split `Dockerfile.mcp` into thin vs ML images

**Replace** the one-image fleet with at least two Dockerfiles (core HTTP MCPs vs rag/whisper/security).

- Size: documents/tts/research/proxmox/sandbox/channels could drop the 6.88+0.93+1.44 GB ML stack **per unique image**. After today’s serial build those layers are already shared, so daemon disk would **rise** unless the ML image is the only one that holds them: two unique stacks instead of one.
- Shared-layer reuse: worse than today.
- Rebuild: more Dockerfiles; weekly job already iterates compose build services.
- Patching: two apt/pip surfaces.
- arm64: same slim base.
- Debugging: smaller images help `docker exec` only if the service no longer carries unused CUDA libs.
- Upkeep: compose `dockerfile:` lines, `security_sweep.py` hints, `tests/unit/test_dependency_drift.py` Dockerfile list. Breakage: any service that lazy-imports Docling, torch, or faster-whisper and was moved to the thin image. Rule 9 still forbids merging with `Dockerfile.pipeline`.

A full per-service Dockerfile (twelve images) matches Docker’s “one concern” advice ([best practices](https://docs.docker.com/build/building/best-practices/)) and would make documents closer to pipeline’s 410 MB, at the cost of twelve pip resolutions and lost layer sharing. Not the first step.

### E. Switch the base to Alpine, distroless, or Chainguard

**Replace** `python:3.14.11-slim`.

- Alpine: arm64 tags exist (`3.14.11-alpine` on Docker Hub, 2026-12-19). musl wheels are incomplete (PEP 656; PythonSpeed 2026-01-30). onnxruntime, torch, ctranslate2, and CAD’s OCP/VTK are the packages that would hurt.
- Distroless `python3-debian13`: arm64 listed (distroless README, 2026-12-19). No shell; `mcp-entrypoint.sh` is `/bin/sh` (`scripts/mcp-entrypoint.sh:1`); sandbox needs a docker CLI; proxmox needs `ssh`. Multi-stage can work and would save tens of MB of base, not the CUDA stack.
- Chainguard Python: arm64, ~26 MB compressed latest (Chainguard versions page, 2026-12-19). Same distroless constraints; public tags vs paid pins change upkeep.

None of these options removes the 6.88 GB CUDA layer or the 3.5 GB checkout COPY. They are the wrong lever for this image.

### F. Drive `Dockerfile.mcp` from `uv.lock`

**Change** install method, keep slim.

- Size: similar unless combined with B and C; lock currently **records** CUDA torch for Linux.
- Rebuild: more reproducible than floating `pip install "torch"` via pyannote/docling.
- arm64: lock already has manylinux aarch64 wheels (`uv.lock:7523`).
- Upkeep: Dockerfile and lock stay in sync (`tests/unit/test_dependency_drift.py`). CPU torch still needs an index override; uv.lock’s PyPI torch is the CUDA build.

## Recommendation

**Keep** the shared `python:3.14.11-slim` MCP image, serial rebuild, the pipeline/MCP Dockerfile split, and the separate CAD/browser/Open WebUI images. **Change** what goes into that shared image, in this order:

1. **Smallest first step:** add a repo-root dockerignore that excludes the gitignored live stores the rebuild currently copies (`security/core/results/captures/`, compliance `private/`, `compliance_store.db` and its WAL/SHM/backups, CIP PDFs, and the other `.gitignore` result globs). Do not ignore tracked catalog files. This needs no Python change.
2. Replace `chown -R portal:portal /app` with `COPY --chown` on each COPY (`Dockerfile.mcp:90-107`, same pattern on `Dockerfile.cad:68-76`).
3. Install CPU torch/torchaudio/torchvision from `https://download.pytorch.org/whl/cpu` before Docling or security can pull PyPI’s CUDA wheel. Drop `pyannote.audio` and `kokoro-onnx` from `Dockerfile.mcp:52-58`; whisper and TTS no longer use them (`whisper_mcp.py:265-266`; `tts_mcp.py:7-8`). Keep faster-whisper for the non-MLX fallback. Keep Docling model prefetch for offline RAG (`Dockerfile.mcp:74-77`).
4. Leave Alpine, distroless, and Chainguard unadopted for size. Revisit a thin/ML split only after B+C, and only if a measurement shows daemon disk or pull size still hurts.

Do not merge `Dockerfile.pipeline` with `Dockerfile.mcp` (`CLAUDE.md` rule 9). Pipeline is 410 MB because it never installs this stack.

### What could break, per service

| Change | documents | tts | whisper | sandbox | security | memory | rag | research | proxmox | binresearch | channels | cad |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dockerignore live stores | low | low | low | low | low if classifier does not read captures | low | low | low | low | low | low | low; CAD also copies modules |
| `COPY --chown` | entrypoint still drops to `portal` (`mcp-entrypoint.sh:38-40`) | same | same | same | same | Lance volume chown stays in entrypoint (`mcp-entrypoint.sh:11-14`) | same | same | SSH key staging stays (`mcp-entrypoint.sh:25-36`) | same | same | same |
| CPU torch | unused today | unused | unused by faster-whisper | unused | **must** still classify on CPU | unused | **Docling** must run on CPU torch | unused | unused | unused | unused | CAD probe imports torch only if present (`capabilities.py:27-34`) |
| drop pyannote | — | — | speakers path is host-only | — | — | — | — | — | — | — | — | — |
| drop kokoro-onnx | — | health must stay `proxy:mlx-speech` | — | — | — | — | — | — | — | — | — | — |

### Live checks (orchestrator)

After a trial rebuild with `./launch.sh rebuild` from the live checkout, not this worktree:

```bash
docker images --format '{{.Repository}} {{.Size}}' | grep portal-5-mcp
docker image inspect portal-5-mcp-documents:latest --format '{{.Size}} {{.Architecture}}'
docker history portal-5-mcp-documents:latest
docker exec portal5-mcp-documents du -sm /app/portal /usr/local/lib/python3.14/site-packages/nvidia /usr/local/lib/python3.14/site-packages/torch
docker exec portal5-mcp-documents python -c 'import torch; print(torch.__version__, torch.cuda.is_available())'
curl -sS http://127.0.0.1:8913/health
curl -sS http://127.0.0.1:8915/health
curl -sS http://127.0.0.1:8916/health
curl -sS http://127.0.0.1:8919/health
curl -sS http://127.0.0.1:8920/health
curl -sS http://127.0.0.1:8921/health
curl -sS http://127.0.0.1:8926/health
```

Pass: `/app/portal` near the tracked tree (~tens of MB, not 3369 MB); `nvidia` absent or tiny after the CPU-torch step; `torch.__version__` ends with `+cpu` (or CUDA is absent) and security/RAG health still `ok`; TTS health still `proxy:mlx-speech`; CAD `/health` ok and `/app/portal` likewise shrunk. Fail: COPY still ~3.5 GB; `2.16.0+cu132` remains after the CPU index change; any of those health bodies leave `ok`.

This lane did not rebuild. Current live sizes above are the baseline those checks compare against.
