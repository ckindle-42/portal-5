# Portal 8.0.0 — How-To Guide

---

## 1. Quick Start

<!-- WIKI:GENERATED unit=unit-HOWTO-1-quick-start -->
Complete working examples for every feature. Each section shows: what it does, how to activate it, a working example, and how to verify.

**What:** Launch the entire platform with one command.

```bash
git clone https://github.com/ckindle-42/portal-5.git
cd portal-5
./launch.sh up
```

The `up` case in `launch.sh` copies `.env.example` to `.env` when it is missing, regenerates any secret still set to `CHANGEME` via `bootstrap_secrets` and the secret-repair loop, creates the shared workspace tree under `~/AI_Output`, pulls the Docker images, auto-starts the native services, checks hardware, and brings the compose stack up. A first run downloads images and model weights, so it takes tens of minutes rather than seconds; subsequent runs are near-instant.

When the stack is ready `launch.sh` prints the service URLs:

- Open WebUI: `http://localhost:8080`
- SearXNG: `http://localhost:8088`
- Grafana: `http://localhost:3000`
- Prometheus: `http://localhost:9090`

`ENABLE_REMOTE_ACCESS=true` in `.env` makes Open WebUI bind to `0.0.0.0` instead of loopback, and `WEBUI_LISTEN_ADDR` is written back into `.env` so external restarts keep the same binding.

**Verify:**
```bash
./launch.sh status
```

### Why

First-run bootstrapping lives inside the `up` case rather than in a manual checklist so every post-clone dependency — env file, secrets, workspace tree, Docker images, model weights — is generated or fetched by one command and a fresh checkout converges to the same running stack as an old install. The secret-repair loop also makes an interrupted first run self-healing: re-running `up` regenerates whatever placeholder value is left over.
<!-- /WIKI:GENERATED -->

---

## 2. Chat with AI

<!-- WIKI:GENERATED unit=unit-HOWTO-2-chat-with-ai -->
**What:** Open WebUI connects to Portal Pipeline, which routes each request to the best-fit model.

**How:** Open `http://localhost:8080` and sign in with the admin credentials from `.env` — `OPENWEBUI_ADMIN_EMAIL` / `OPENWEBUI_ADMIN_PASSWORD`, the latter auto-generated on first run and printed by `launch.sh`. Open WebUI's `OPENAI_API_BASE_URL` points at the pipeline's `http://portal-pipeline:9099/v1` in `deploy/portal-5/docker-compose.yml`, so every chat flows through the router.

**Example — general chat:**
1. Select `Portal Auto Router` from the model dropdown
2. Type: `Explain how Docker networking works`
3. The `auto` workspace's `model_hint` (`huihui_ai/qwen3.5-abliterated:9b-ctx8k` in `config/portal.yaml`) selects the model served via Ollama

The `auto` workspace is special: when no explicit model is chosen, the LLM intent classifier (`_route_with_llm`, Layer 1 in `portal/platform/inference/router/routing.py`) picks the best-fit workspace, falling back to weighted keyword scoring (`_detect_workspace`, Layer 2) on low confidence or timeout. `DEFAULT_MODEL` in `.env.example` only sets Open WebUI's default picker selection.

**Verify routing:** run `./launch.sh status`, or `curl http://localhost:9099/v1/models` with `PIPELINE_API_KEY` as the bearer token.

### Why

Routing is deliberately split from serving: Open WebUI only knows one OpenAI-compatible endpoint, and the pipeline decides which workspace and model answer. Keeping the chat UI that thin means model selection, persona overrides, and tool grants can all evolve inside `config/portal.yaml` and `routing.py` without any Open WebUI change, and the layered classifier makes the router both fast (embeddings, keywords) and accurate (LLM) without blocking the request on the classifier.
<!-- /WIKI:GENERATED -->

---

## 3. Workspaces

<!-- WIKI:GENERATED unit=unit-HOWTO-3-workspaces -->
**What:** Each workspace routes to a specialized model and activates the relevant tools.

**How:** Workspaces are defined in `config/portal.yaml` under the `workspaces:` block — each entry declares `module`, `name`, `model_hint`, `tools`, and `expose_to_owui`. Select one from the model dropdown; the exposed ones are exactly those with `expose_to_owui: true`. `./launch.sh sync-config` regenerates the derived artifacts (`workspace_routing` in `config/backends.yaml`, `.mcp.json`, and the Open WebUI workspace presets under `imports/openwebui/workspaces/`) so `config/portal.yaml` stays the single source of truth.

`thinking_budget` is an optional positive integer on a workspace or a variant (`dab8ff79`). Streaming and non-streaming chat completions, and every chain hop, pass it through `_inject_omlx_options` or `_inject_ollama_options`. On oMLX it is forwarded as the top-level field `thinking_budget`. A value already present on the request is kept; the seat value is filled in only when the field is absent. Ollama does not receive the integer: `to_native_request` omits it from `/api/chat`. `card_thinking_level` maps it to the nearest name in that model's card `thinking_budget_levels`, and that name is sent as `think` only when the request has no `think` yet and the seat's `think` is not false. With no documented levels the integer is left unused and a debug line records that it was ignored. The OpenAI-shaped body keeps the integer so a later hop still sees the caller's value. Council payloads are built beside those injectors and do not receive this field. `settings_audit` treats a positive `thinking_budget` as a bound for `thinking_unbounded`, the same way it treats `predict_limit`.

For the full live roster (production + eval workspaces, module, model hint) use `unit-fact-workspace-roster` — do not maintain a second handwritten table here. A few flagship examples verified against `config/portal.yaml`:

| Workspace | model_hint (Ollama) | Key tools |
|---|---|---|
| `auto` (Portal Auto Router) | `huihui_ai/qwen3.5-abliterated:9b-ctx8k` | LLM intent classifier routes onward |
| `auto-daily` | `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k` | web_search, create_word_document, execute_python |
| `auto-coding` | `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` | execute_python, execute_nodejs, execute_bash |
| `auto-security` | `hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx8k` | web_search, classify_vulnerability, execute_bash |
| `auto-documents` | `gemma4:26b-a4b-it-qat-ctx32k` | create_word_document, create_excel, create_powerpoint |
| `auto-music` | `lfm2.5:8b-ctx8k` | music_start, music_status, music_models, speak, clone_voice, register_voice |
| `auto-vision` | `qwen3-vl:32b-ctx16k` | transcribe_audio, generate_image |

The `auto-daily` seat is now the Nemotron 3.5 Lightning 30B-A3B text-only lane (no vision tower); image turns on that seat reroute to the `auto-vision` workspace at the router.

`auto-video` is the alias of `auto-audio::video`, exposed with `video_start` / `video_status` (gated by the `video` module — see `unit-fact-module-states` and the Video Generation unit). Eval workspaces (the `bench-*` set) additionally require `PORTAL_ENABLE_EVAL=1` at pipeline startup.

**Example — coding:** select `Portal Code Expert` and ask a coding question; `auto-coding` answers with Qwen3.8-27B and its sandbox tools (`execute_bash`, `execute_python`, `sandbox_status`) run code on request.

### Why

Workspaces are pure configuration, not code. Putting name, model hint, tool grants, and OWUI exposure in one YAML block means adding or tuning a lane never requires a pipeline code change, and the module-toggle layer can hide an entire workspace family at sync time. Mechanically deriving the presets keeps the dropdown and routing in lockstep, which is why `sync-config` idempotence is enforced by the test suite.
<!-- /WIKI:GENERATED -->

---

## 4. Personas

<!-- WIKI:GENERATED unit=unit-HOWTO-4-personas -->
**What:** Pre-configured specialist prompts that shape the AI's behavior.

**How:** Personas live as one YAML file each under `config/personas/`. During seeding, `scripts/openwebui_init.py` publishes each persona by its `delivery`: a `persona` (the default) becomes an Open WebUI model preset bound to its `workspace_model` and optional `variant`, while a `role` becomes a `/slug` prompt in Open WebUI's prompt library and applies its variant only when the role's `workspace_model` is the routed engine. A chat request whose `model` is a persona slug also gets that prompt from the pipeline (`preinject._inject_persona_system_prompt`): the loaded `system_prompt` (inline, or the `prompt_template` body), skipped when the request's system message already equals it, and placed ahead of a different caller system message. Workspace `system_prompt_append` still follows. Select a persona from the model dropdown alongside workspaces, or type `/slug` in a chat to apply a role.

**Available personas:** query `unit-fact-persona-roster` for the computed live count, module ownership, workspace binding, and model pins. Do not maintain a second handwritten roster here.

To inspect the live module breakdown:

```bash
python3 -m portal.platform.inference.cli module list
```

**Example — red team:**

1. Select `Red Team Operator`.
2. Ask for an attack-surface analysis or lab-scoped exercise.
3. `config/personas/redteamoperator.yaml` declares `workspace_model: auto-security` and `variant: redteam`; the pipeline resolves the variant through `_resolve_workspace_variant` in `portal/platform/inference/router/preinject.py`, applying `auto-security`'s redteam variant model, prompt, and empty tool grant.

**Verify personas exposed by the pipeline:**

```bash
curl -s http://localhost:9099/v1/models \
  -H "Authorization: Bearer ${PIPELINE_API_KEY}" \
  | python3 -c "import sys,json; [print(m['name']) for m in json.load(sys.stdin)['data']]"
```

`PIPELINE_API_KEY` lives in `.env` (auto-generated on first `up`); the pipeline's `list_models` handler (`portal/platform/inference/router/handlers.py`) serves workspaces plus the IDE-curated persona entries so external pickers agree with Open WebUI.

### Why

Personas are data, not code: one YAML per persona means adding a specialist never touches the pipeline, and the workspace-model binding guarantees a persona is always served by the model family it was written for. Routing a persona through a workspace variant rather than a standalone workspace keeps model, prompt, tool grants, and guardrail posture in one place instead of duplicating them across near-identical workspaces.
<!-- /WIKI:GENERATED -->

---

## 5. Code Generation & Execution

<!-- WIKI:GENERATED unit=unit-HOWTO-5-code-generation-execution -->
**What:** Generate code with AI and execute it in an isolated Docker-in-Docker sandbox.

**Activate:** Select `Portal Code Expert` (`auto-coding`) from the model dropdown. Its `tools` list in `config/portal.yaml` grants `execute_python`, `execute_nodejs`, `execute_bash`, and `sandbox_status`; the sandbox MCP's full surface also includes `execute_powershell` and the session tools `list_sessions` / `reset_session` (manifest: `config/inference/tools_manifest_code_sandbox_mcp.json`). Sessions persist an interpreter between calls, so long tasks keep state instead of re-seeding a throwaway container each time.

**How:** Execution runs through `portal/modules/coding/tools/code_sandbox_mcp.py`, the sandbox MCP server on the `portal5-mcp-sandbox` container. Each tool launches a throwaway container from an image (`python:3.11-slim`, `node:20-alpine`, `alpine:latest` by default) inside the Docker-in-Docker daemon, with a default `SANDBOX_TIMEOUT` of 30 seconds, no network (`SANDBOX_ALLOW_NETWORK=false`), and a small memory ceiling. Attached uploads are bind-mounted read-only at `/workspace/uploads` inside the sandbox.

Environment knobs live in `.env`: `SANDBOX_TIMEOUT`, `SANDBOX_ALLOW_NETWORK`, and `SANDBOX_LAB_EXEC`. The last one swaps in the attack-image lab envelope used by the `-exec` security variants, widening the timeout and enabling a routable lab network (`$LAB_TARGET_*`). Pass an explicit `timeout` argument per call when a task may run long; the ceiling is enforced by the server, not the caller.

### Why

Code execution must never touch the host directly, so the sandbox MCP shells out to a Docker-in-Docker daemon with throwaway containers, a strict default timeout, and networking disabled by default. Because the isolation posture is expressed as env flags rather than hardcoded, the same tool surface serves both the locked-down default lane and the authorized lab-exec lane without duplicating handlers.
<!-- /WIKI:GENERATED -->

---

## 6. Security Analysis

<!-- WIKI:GENERATED unit=unit-HOWTO-6-security-analysis -->
**What:** One base workspace (`auto-security`) covering research, simulation, and execution tiers. The former sibling workspaces collapsed into `?variant=` query params (or a persona's `variant:` field) are resolved by `_resolve_workspace_variant` in `portal/platform/inference/router/preinject.py` instead of separate workspace ids. The complete variant catalog — including the newer `blueteam-orchestrated` and `blueteam-council` — is defined under `auto-security.variants` in `config/portal.yaml`; `unit-fact-security-variants` is the live index.

Verified variant summary from `config/portal.yaml`:

| Variant | Tier | Model hint | Tools |
|---|---|---|---|
| *(base)* | Research | `hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx8k` | web_search, web_fetch, classify_vulnerability, execute_python, execute_bash, kb_search, kb_list |
| `uncensored` | Research | `Inkling-2-Mini-abliterated-oQ4e-mtp` (Ollama failover `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k`) | execute_bash, execute_python, remember, recall |
| `redteam` | Simulation | `huihui_ai/qwen3.5-abliterated:9b-ctx8k` | none |
| `redteam-deep` | Simulation | `supergemma4-26b-uncensored:Q4_K_M-ctx64k` | none |
| `blueteam` | Research | `granite4.1:8b-ctx8k` | web_search, web_fetch, classify_vulnerability, kb_search, kb_list |
| `pentest` | Execution | `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4` | execute_bash, execute_python, web_search |
| `purpleteam` | Simulation, 2-hop | `huihui_ai/qwen3.5-abliterated:9b-ctx8k` → `granite4.1:8b-ctx8k` | none |
| `purpleteam-deep` | Simulation, 4-hop | abliterated → granite → `qwen3-coder:30b-a3b-q4_K_M` → `qwen3.6:27b-q4_K_M` | none |
| `purpleteam-exec` | Execution, 4-hop | `supergemma4-26b-uncensored:Q4_K_M-ctx64k` → same chain | execute_bash, execute_python, web_search |

The `pentest` variant runs inside the `portal5-attack` Kali image with `$LAB_TARGET_*` env vars pre-injected and a hard prompt constraint that it open with a live `execute_bash` call. Note the `pentest` model is the Qwen3.6-35B HauhauCS abliterated MoE, which replaced an earlier `gemma-4-abliterated:E2b-qat` pick after that model failed the tool-call reliability gate.

### Why

Collapsing the sibling workspaces into one base plus variants removed duplicate model registrations, prompt text, and tool grants that had drifted apart. The variant mechanism is a pure config transform applied at request time, so a tier change (an extra hop, a guardrail flip) is an edit to `config/portal.yaml`, not pipeline code, and the same resolution path serves both `?variant=` query params and persona `variant:` fields.
<!-- /WIKI:GENERATED -->

### Estate investigations

The `security-reviewer` chat starts and reads investigations through the internal
`security-investigator` seat. Both use `Qwen4-35B-A3B-oQ4e-mtp` with the card's thinking sampling
(temperature 1.0, top_p 0.95, top_k 20, min_p 0); chat keeps low reasoning effort and the hunter
keeps high. They share one model, and an investigation does not accept a different served model
silently. `investigation_start` defaults to 25 queries per investigator, 40 for the lead, 6 parts,
and 4 investigators at once; follow-up and challenge settings remain those in the workspace.
Use `investigation_follow` for progress and `investigation_read` for the first page, evidence rows,
coverage, or a session turn.

---

## 7. Document Generation

<!-- WIKI:GENERATED unit=unit-HOWTO-7-document-generation -->
**What:** Generate Word (.docx), Excel (.xlsx), and PowerPoint (.pptx) files from chat.

**Activate:** Select `Portal Document Builder` (`auto-documents`) from the model dropdown. Its `tools` list in `config/portal.yaml` grants `create_word_document`, `create_excel`, `create_powerpoint`, the matching `read_*` tools, and `transcribe_with_speakers`, so the Documents tool is available automatically in that workspace.

**How:** Documents are produced by the `portal-documents` MCP server (Docker container at port 8913, code under `portal/modules/documents/tools/`), which builds the bytes with `python-docx`, `openpyxl`, and `python-pptx`. Files are written to the shared workspace's `generated/documents/` directory and returned with a `download_url`. The `auto-documents` system prompt requires the model to include that link in its reply so the user can download the file from the chat.

### Why

Document output is a two-part contract: the MCP server owns the byte-level format work while the workspace prompt owns the chat behavior (always returning a download link). Keeping generation in a dedicated MCP means the same file-producing tools are available to any workspace that lists them, and writing into the shared workspace means files are immediately reachable by other services and by the host.
<!-- /WIKI:GENERATED -->

---

## 8. Image Generation

<!-- WIKI:GENERATED unit=unit-HOWTO-8-image-generation -->
**What:** Generate and edit images with MLX-native MFLUX — `flux2-klein` (fast 4-step default, Apache 2.0), `flux3-klein` (16-step quality / multi-reference), `qwen-2.1` (2.1-turbo, best for legible text and instruction edits), `z-image` (permissive photoreal fallback).

**Activate:** `./launch.sh install-mflux` installs the MFLUX MCP as a host-native launchd service on port 8933 (Apple Silicon only — a Docker container cannot reach the Metal GPU; pinned `mflux==0.24.0` on Python >=3.11). `./launch.sh pull-mflux-models` pre-pulls the weights through each family binary. The `auto-audio::image` workspace (`Portal Image Creator`) grants `generate_image` / `edit_image` / `image_start` / `image_status`; `auto-vision` grants the same image tools.

**How:** `portal/modules/media/tools/mflux_mcp.py` shells out to the `mflux-generate-*` family CLIs (`mflux-generate-flux2`, `-flux3`, `-qwen-2.1`, `-z-image-turbo`, and their `*-edit` variants). Call `image_start(prompt, model, …)` for anything multi-minute — it returns a job id immediately and the render continues after the chat turn ends. In a later turn, `image_status(job_id, wait_s=20)` returns stage progress or the finished `{PORTAL_PUBLIC_URL}/api/v1/files/<id>/content/<name>` download URL; poll again in another turn if still running. `generate_image(prompt, model, width, height, steps, seed)` stays synchronous (900s budget) for quick jobs. `edit_image(image_url, prompt, model)` does instruction editing through the family's `*-edit` binary with repeatable `--image-paths`; `image_url` is a public http(s) URL or an already-uploaded file name (SSRF-gated by `assert_public_http_url`). Every job passes a `mflux:<model>` key through the Tier-1 admission check, which asks the Pipeline's `/admin/reclaim-idle` to evict idle LLM residents before refusing. Outputs land in `generated/images/` and publish through Open WebUI's files API. Peaks: `flux2-klein` ~18 GB (measured), `flux3-klein` ~23 GB and `qwen-2.1` ~26 GB (sourced/reasoned bounds).

### Why

Image generation runs on the host MLX layer alongside speech/transcription/embeddings — one accelerator path, no Docker-to-Metal bridge, clean per-module removability. It replaced a ComfyUI-based path that could not run on this hardware (Metal has no FP8). The async start/status surface keeps multi-minute jobs alive across chat turns (the 60s dispatch kill and 20-hop cap no longer bite), and the admission check refuses an oversized job before it OOMs the 64 GB box.
<!-- /WIKI:GENERATED -->

---

## 9. Video Generation

<!-- WIKI:GENERATED unit=unit-HOWTO-9-video-generation -->
**What:** Generate short clips (with synchronized audio) from a text prompt or animate a still image, via MLX-native LTX-2.5 — or the opt-in Wan2.2-TI2V-5B fallback.

**Module-gated:** `config/portal.yaml` owns the `video` toggle (`unit-fact-module-states`); when disabled, `sync-config` drops the `auto-audio::video` workspace from the presets and the `video_mlx` fleet entry (port 8935) from `launched_mcp_ids` until `portal module enable video` flips it. What stays off even after that is the engine: LTX-2.5 is a host-native MLX install (Apple Silicon only, no Docker-to-Metal bridge) that a fresh box lacks until `./launch.sh install-video-mlx` (clones `dgrauet/ltx-2-mlx`, `uv sync`) and `./launch.sh start-video-mlx` are run. It runs an 18–26GB MLX working set, is thermally punishing on a 64 GB box, and produces preview-grade clips practically capped at ~4–6 s.

**How:** `video_start(prompt, model, width, height, frames, seed, fps, image_url, quality)` returns a job id immediately; end that chat turn while the render continues. In a later turn, `video_status(job_id, wait_s=20)` returns progress or the finished download URL; poll again in another turn if it is still running. `video_models()` lists the roster. Frames snap to the LTX `8k+1` grid. `quality='fast'` runs `--distilled`, `quality='hq'` runs the two-stage pass (TeaCache is upstream-2.3-only and is not exposed). Default pack `ltx-2.5-q4` (int4; replaced LTX-2.3 after the 2026-10-28 A/B); `wan2.2-5b` (mlx-video, silent MP4) is the opt-in Apache-2.0 fallback installed by `./launch.sh install-video-mlx wan`. Jobs run several minutes; a size-aware `video_mlx:ltx-2.5-q4-512|-704` admission key gates each one, and the Tier-1 check asks the Pipeline to evict idle LLM residents before refusing. The renderer is a subprocess per job, so Metal memory returns to macOS when it exits. Output is an mp4 under `${AI_OUTPUT_DIR}/generated/videos/` published through Open WebUI's files API.

### Why

Video is the heaviest media surface, so the engine stays a separate host install a fresh box opts into, and enablement is a config toggle (`unit-fact-module-states`), not a code path. Keeping it a real module rather than deleted code means enabling or disabling is a one-command toggle, not a rebuild.
<!-- /WIKI:GENERATED -->

---

## 10. Music Generation

<!-- WIKI:GENERATED unit=unit-HOWTO-10-music-generation -->
**What:** Generate full songs — lyrics/vocals or instrumental — from text. The primary engine is ACE-Step 1.5 XL-Turbo. MiniMax-Music3 8-bit is the selectable fallback.

**Activate:** `./launch.sh install-music`, then `portal module enable music` and `./launch.sh sync-config`. Select `auto-audio::music` (alias `auto-music` through 2026-12-31). Tools: `music_start`, `music_status`, `music_models`, plus speech and transcription.

**How:** `music_mcp.py` (port 8912) does not hold weights. `music_start` admits memory, then spawns `music_worker` and returns a job id immediately. End that chat turn; in a later turn, poll `music_status(job_id, wait_s=20)`. A poll returns progress or the completed `download_url`, so a long render never has to outlive one chat request. Default engine `acestep` is 8 steps and up to 600 seconds. `engine=minimax` is 30 steps and up to 300 seconds. Lyrics use `[Verse]`/`[Chorus]` or `[Instrumental]`. `task_type` is `text2music`, `repaint`, `cover`, or `extend`. Edits need `source`. Output is a wav in `generated/music`.

**What changed:** The PocketAiHub MiniMax in-process server and the ACE-Step proxy plus `acestep-api` pair are gone. One host-native MCP remains; query `unit-fact-module-states` for its live enable state. The 2026-08-27 dual-daemon comparison (2B sft, two launchd jobs, ~23–40 GB) does not describe this path. The 2026-11-19 media trace generated a wav end-to-end on this host (system free memory fell to ~22% at the peak); speed and AudioBox scores for XL-Turbo remain unmeasured.

### Why

A subprocess per job is how idle RAM returns: the child exits and the MCP stays small. Polling in later turns keeps a song independent of the chat request deadline. The engine is a separate host install (`./launch.sh install-music`), and enablement is an operator's config toggle (`unit-fact-module-states`), not a code path.
<!-- /WIKI:GENERATED -->

---

## 11. Text-to-Speech

<!-- WIKI:GENERATED unit=unit-HOWTO-11-text-to-speech -->
**What:** Convert text to spoken audio using MLX-native speech (Kokoro narration + Higgs Audio v2 voice cloning).

**Activate:** Select `Music Producer` (`auto-music`) from the model dropdown. The TTS tools (`speak`, `clone_voice`, `register_voice`, `list_voices`) are granted by `auto-music`'s `tools` list in `config/portal.yaml` — they are not available in every workspace.

**How:** The host-native MLX speech server (`scripts/mlx-speech.py`, port 8918) provides Kokoro narration (default backend, `af_heart` default voice), Higgs Audio v2 voice cloning (`MLX_CLONE_MODEL` swaps the engine), and Qwen3-TTS CustomVoice/VoiceDesign. Start it with `./launch.sh start-speech` — `_launch_start_speech` in `scripts/lib/services.sh` requires Apple Silicon and `mlx-audio`, warms the clone model, and models otherwise load lazily on the first request. The Docker `mcp-tts` container (port 8916, `portal/modules/media/tools/tts_mcp.py`) proxies every tool to port 8918. Generated audio is published through Open WebUI's files API (`OWUI_API_KEY` in `.env`); the tool returns a `${PORTAL_PUBLIC_URL}/api/v1/files/{id}/content` link served on `:8080`.

**Cloning:** `speak(voice="clone:/path/to/ref.wav")` for a one-off clone from a 5-15s clip, or register a reusable trainer voice once and reuse it as `voice="trainer:<name>"`. Register via the `register_voice` tool, `POST /v1/voices` (`{name, reference_audio, reference_text}`), or `scripts/register_trainer_voice.py --audio <clip> --name <name> --text "<transcript>" --test`, which cleans the recording (mono, silence-trimmed, peak-normalised) before registering. In OWUI, upload the clip and call `register_voice` with just the name and transcript — the reference resolves from the upload. Profiles persist under `${VOICE_PROFILES_DIR:-~/.portal5/voice_profiles}/<name>/`. The engine reads only the first ~10-15s of the reference, so a tight, expressive clip beats a long flat one; output is 24 kHz with no provenance watermark (see KNOWN_LIMITATIONS P5-SPEECH-CLONE-001).

**Example prompts (in the `Music Producer` workspace):**

- *Register a trainer voice* — attach a 12-15s recording to the message, then: `Register this as my trainer voice under the name "chris". Transcript: "<the exact words spoken in the clip>"`. The transcript must match the clip verbatim; the reference resolves from the upload, so no file path is needed.
- *Narrate with a registered voice* — `Narrate the following as trainer:chris — "Welcome back. Today we cover incident response drills and the escalation path for a suspected credential compromise."`
- *One-off clone without registering* — attach a clip, then: `Speak this in the attached voice: "Your training module for today is ready."` (uses `clone_voice`, which resolves the most recent upload when no path is given).
- *Plain narration, no cloning* — `Read this aloud in a calm American female voice: "..."` (Kokoro, `af_heart`).
- *List what's available* — `What voices can you speak with?` (calls `list_voices` — Kokoro presets, Qwen3 speakers, and registered trainer profiles).

Re-registering the same name overwrites the profile; `DELETE /v1/voices/<name>` removes it.

### Why

Speech is an audio runtime, not part of the chat inference tier, so it runs outside Ollama entirely: a native server on Apple Silicon uses the Metal GPU for fast synthesis while the MCP tool layer keeps the model-facing call uniform. Lazy model loading keeps `start-speech` cheap to bring up — the first utterance pays the load cost, not the startup command. Cloning is a separate model (Higgs Audio v2) rather than Qwen3-TTS, whose Chinese-accented English was wrong for an American-English trainer voice; the operator picked Higgs over Chatterbox in the fidelity gate.
<!-- /WIKI:GENERATED -->

---

## 12. Speech-to-Text (ASR)

<!-- WIKI:GENERATED unit=unit-HOWTO-12-speech-to-text-asr -->
**What:** Transcribe audio files to text — MLX-native ASR, with a Docker Whisper fallback for non-Apple-Silicon nodes.

**Activate:** Pick the **🎙️ Portal Audio Analyst** workspace (`auto-audio`) — it is the transcription home and grants both `transcribe_audio` (plain) and `transcribe_with_speakers` (speaker-labelled). `transcribe_audio` is also granted in `auto-music`, `auto-daily`, and `auto-vision` for lanes that occasionally need a quick transcript (`config/portal.yaml`); it is not enabled everywhere.

**How:** Drop the audio file in the chat and ask ("transcribe this" / "who said what"). The host-native MLX Transcribe server (`scripts/mlx-transcribe.py`, port 8924, `./launch.sh start-transcribe`) backs both tools on Apple Silicon: `transcribe_audio` is Parakeet-TDT-v3 (transcript + word timestamps), `transcribe_with_speakers` adds Sortformer speaker diarization merged at the word level — see the Diarized Transcription unit. Either tool auto-detects the most recently uploaded file when called with no argument, and **always writes three sidecars** — JSON, Markdown, and Word (`.docx`) — into `~/AI_Output/generated/transcripts/`, returning `md_url` / `docx_url` download links in the response. The Docker `mcp-whisper` server (port 8915, `portal/modules/media/tools/whisper_mcp.py`) proxies to :8924 first and only falls back to in-Docker faster-whisper (`large-v3-turbo`, no diarization) on non-Apple-Silicon nodes.

**Open WebUI transcription:** OWUI's microphone input and audio-upload transcription use this same server through its OpenAI-compatible `POST /v1/audio/transcriptions`. `deploy/portal-5/docker-compose.yml` sets `AUDIO_STT_ENGINE=openai` with `AUDIO_STT_OPENAI_API_BASE_URL=http://host.docker.internal:8924/v1` (OWUI appends `/audio/transcriptions`, so the base carries `/v1`), `AUDIO_STT_MODEL=parakeet-tdt-0.6b-v3` and a placeholder bearer (`portal-stt` — the service authenticates nothing). That path returns `{"text": …}` from Parakeet with no sidecars and no speaker labels; diarization stays with the `transcribe_with_speakers` tool.

**Pre-flight:** `./launch.sh pull-asr-models` (or `.venv/bin/python3 scripts/fetch_mlx_asr_models.py`, `--check` to verify only) — idempotent: each model id is verified in the configured `HF_HUB_CACHE` / `HF_HOME` cache and only missing ones are downloaded. Both host audio services run under `HF_HUB_OFFLINE=1`, so nothing can be fetched at request time; without this step neither can serve. It fetches the three ids the services load: `mlx-community/parakeet-tdt-0.6b-v3` and `mlx-community/diar_sortformer_4spk-v1-fp32` for :8924, `mlx-community/Qwen3-ASR-1.7B-8bit` for :8918.

**Fallback when a model is missing:** `/health` reports `asr_available: false` (and `diarization_available`), and `/v1/audio/transcriptions` answers an honest `503` with `reason: asr_model_not_cached` and the fetch command in the body — never a blind 500. Open WebUI itself keeps working: chat, uploads, and the MCP transcription tools (which reach in-Docker faster-whisper through `mcp-whisper`) are unaffected; only OWUI's own mic/auto-STT call fails, with the fix named in the error. Run the fetch, then `./launch.sh start-transcribe` so the service restarts onto the warmed cache.

### Why

The server emits the Markdown and `.docx` alongside the canonical JSON in the same step as the transcription itself, rather than leaving the Word document to a second model-driven `create_word_document` call. That makes the artifacts deterministic — they exist whether or not the model completes the chat turn — and collapses what used to be a two-workspace, persona-chained flow into one tool call. Transcription stays workspace-scoped because ASR is not free — each engine loads a model and takes GPU time — so the capability rides audio-heavy lanes while general chat stays lean.
<!-- /WIKI:GENERATED -->

### Diarized Transcription (Speaker-Labeled Transcripts)

<!-- WIKI:GENERATED unit=unit-HOWTO-diarized-transcription-speaker-labeled-transcripts -->
**What:** Pick the **🎙️ Portal Audio Analyst** workspace (`auto-audio`), drop an audio file, ask "who said what", and get back a transcript with speaker labels (`SPEAKER_00`, `SPEAKER_01`, …). A single-speaker recording simply comes back as one speaker — you don't have to know in advance. Outputs JSON + Markdown + Word (`.docx`) to the shared workspace at `~/AI_Output/generated/transcripts/`, served as download URLs on port 8924.

**Pre-flight:** none. No HuggingFace token, no gated models.

**Start the service (Apple Silicon):**
```bash
./launch.sh start-transcribe
```
`_launch_start_transcribe` in `scripts/lib/services.sh` pre-downloads Parakeet-TDT-v3 and the Sortformer diarizer (`mlx-community/diar_sortformer_4spk-v1-fp32`), then registers the server (port 8924, `MLX_TRANSCRIBE_PORT`) as a native service. Under launchd it runs with `HF_HUB_OFFLINE=1` and serves strictly from the warmed cache.

**How it works:** Parakeet produces the full transcript with a timestamp on every word. Sortformer produces speaker turns ("speaker 1 from 0.0–12.4s, speaker 2 from 12.4–18.0s, …"). The server assigns each word to the speaker whose turn it overlaps, groups consecutive same-speaker words into turns, and smooths sub-second flicker at the boundaries. Up to 4 speakers. `num_speakers` optionally caps the count.

#### Why

Two models, not one. If the diarizer is skipped (file past `MLX_DIARIZE_MAX_S`) or fails, you still get the complete Parakeet transcript as one speaker with a `warning` — a joint transcribe-and-diarize model that stops early loses the text too. Word-level assignment keeps a speaker change on a word boundary instead of mid-word. Outputting canonical JSON plus Markdown and Word (`.docx`) sidecars in the same step as the transcription — rather than leaving the `.docx` to a second model-driven tool call — means every transcript yields the same three artifacts deterministically, available to any other service and not just the chat thread that requested it.
<!-- /WIKI:GENERATED -->

---

## 13. Web Search

<!-- WIKI:GENERATED unit=unit-HOWTO-13-web-search -->
**What:** Web search via a self-hosted SearXNG instance.

**Activate:** Workspaces opt in with `enable_web_search: true` in `config/portal.yaml` (for example `auto-daily`, `auto-research`, `auto-compliance`); the model then sees `web_search` / `news_search` in its tool grant. `auto-research` even forces `tool_choice: required` because it once narrated a search without completing it.

**How:** The `web_search` tool lives in `portal/modules/research/tools/web_search_mcp.py` and queries the SearXNG container (port 8088) at `SEARXNG_URL`. SearXNG is self-hosted — no third-party AI provider sees queries — but the engines configured in `config/searxng/settings.yml` are public ones (google, duckduckgo, bing, github, stackoverflow), so query strings do reach those engines. If `BRAVE_API_KEY` is set, the tool switches to the Brave backend instead.

### Why

Self-hosting the aggregator keeps the search control plane (which engine, what formatting, what rate limits) under Portal's config rather than inside a model call, while the workspace-level `enable_web_search` flag keeps the capability out of lanes that do not need it. The privacy claim is accurate only about AI providers, which is why the engine list is the grounding for what actually leaves the host.
<!-- /WIKI:GENERATED -->

---

## 14. Document RAG (Knowledge Base)

<!-- WIKI:GENERATED unit=unit-HOWTO-14-document-rag-knowledge-base -->
**What:** Upload documents in Open WebUI and have conversations grounded in their content.

**How:** Two layers provide this. Open WebUI owns the knowledge base itself — chat uploads become a searchable collection through its native RAG, which is out of Portal 5's scope by design. On the pipeline side, workspaces with `auto_rag: true` in `config/portal.yaml` (e.g. `auto-daily`) get automatic knowledge-base context: before answering, the router dispatches a `kb_search` against the `portal-rag` MCP (port 8921) and injects the top snippets into the prompt (`inject_retrieved_context` in `portal/platform/inference/router/context_inject.py`). Workspaces can also grant the explicit `kb_search` / `kb_list` tools for the model to call on demand.

### Why

Document grounding is deliberately split: Open WebUI keeps the uploaded corpus and search index — the durable knowledge store — while the pipeline only reads it at request time through tool dispatch. That separation means a knowledge base works without Portal touching Open WebUI internals, and auto-injection is an opt-in workspace flag so RAG latency only affects lanes that opt into it.
<!-- /WIKI:GENERATED -->

---

## 15. User Management

<!-- WIKI:GENERATED unit=unit-HOWTO-user-management -->
**What:** Control who can sign into Open WebUI: self-registration, an approval gate, and operator-provisioned accounts.

**How:** Self-registration arrives with the `pending` role because `DEFAULT_USER_ROLE=pending` in `.env.example` is the shipped default, and a pending account has no access until an admin promotes it. Two promotion paths exist. The web path is Open WebUI's Admin Panel > Users: locate the pending account and change its role to `user`. The CLI path is `./launch.sh add-user <email> [name] [role]` with an explicit `pending` role, whose role values `scripts/lib/users.sh` documents as `user | admin | pending`. `ENABLE_SIGNUP=true` toggles whether self-registration exists at all.

### Why

Pending-by-default is the deliberate team-deployment posture: nobody gains access silently on a shared box, and every account is either approved or created by an operator. Both registration paths share the same role vocabulary, so the approval gate stays consistent whether a user self-signs or is provisioned from the shell.
<!-- /WIKI:GENERATED -->

---

## 16. Telegram Bot

<!-- WIKI:GENERATED unit=unit-HOWTO-16-telegram-bot -->
1. Message **@BotFather** on Telegram -> `/newbot` -> copy the token
2. Get your Telegram user ID from **@userinfobot**
3. Add to `.env`:
   ```bash
   TELEGRAM_BOT_TOKEN=your-token-here
   TELEGRAM_USER_IDS=your-user-id
   ```
4. Start: `./launch.sh up-telegram` — the `up-telegram` case in `launch.sh` refuses to start when `TELEGRAM_BOT_TOKEN` is unset, then runs `docker compose --profile telegram up -d`
5. Message your bot `/start` to verify — the bot's `/start` handler in `portal_channels/telegram/bot.py` replies

The bot container (`portal-telegram` in `deploy/portal-5/docker-compose.yml`) is profile-gated: plain `./launch.sh up` auto-detects the token and includes the telegram profile, while `up-telegram` forces it. The bot relays messages to the pipeline via `PIPELINE_URL` with `PIPELINE_API_KEY`, `TELEGRAM_USER_IDS` (comma-separated) controls which Telegram users may talk to it, and `TELEGRAM_DEFAULT_WORKSPACE` selects the routing workspace when the user has not set one with `/workspace`.

### Why

A messaging bot is just a thin channel adapter: all the intelligence stays in the pipeline, so the bot container only relays text between Telegram and the OpenAI-compatible router. Making it a compose profile rather than a default service keeps the token-less install clean, and the token auto-detection in `up` means turning the channel on is a one-line `.env` change with no extra command.
<!-- /WIKI:GENERATED -->

---

## 17. Slack Bot

<!-- WIKI:GENERATED unit=unit-HOWTO-17-slack-bot -->
1. Go to https://api.slack.com/apps -> **Create New App** -> **From scratch**
2. Under **OAuth & Permissions** -> add bot scopes:
   `app_mentions:read`, `chat:write`, `channels:history`, `im:history`, `im:read`, `im:write` (Slack-side app configuration)
3. Under **Socket Mode** -> enable it -> generate an **App-Level Token** (xapp-...)
4. Install app to your workspace
5. Add to `.env`:
   ```bash
   SLACK_BOT_TOKEN=xoxb-...
   SLACK_APP_TOKEN=xapp-...
   SLACK_SIGNING_SECRET=...
   ```
6. Start: `./launch.sh up-slack` — the `up-slack` case in `launch.sh` requires both `SLACK_BOT_TOKEN` and `SLACK_APP_TOKEN` before running `docker compose --profile slack up -d`
7. Mention `@portal` in any channel to verify — `portal_channels/slack/bot.py` registers an `app_mention` event handler

The bot container (`portal-slack` in the compose file) receives the three tokens as env vars and runs `python -m portal_channels.slack.bot`. It connects via Socket Mode, so no public webhook or ingress is required. `SLACK_DEFAULT_WORKSPACE` sets the routing workspace for DMs and unmapped channels.

### Why

Slack integration uses Socket Mode precisely because it needs no public endpoint: the app-level token establishes an outbound WebSocket from the bot container, which keeps the whole deployment firewalled. The two-token requirement (bot token for the app, app token for the socket) is why `up-slack` validates both before starting — a half-configured bot fails loudly instead of silently ignoring mentions.
<!-- /WIKI:GENERATED -->

---

## 18. Notifications & Alerts

<!-- WIKI:GENERATED unit=unit-HOWTO-18-notifications-alerts -->
**What:** Get operational alerts and daily usage summaries via Slack, Telegram, Email, Pushover, or a generic webhook.

**How:** The pipeline's notification dispatcher (`portal/platform/inference/notifications/`) fires `AlertEvent` and `SummaryEvent` messages to every configured channel. Enable it with `NOTIFICATIONS_ENABLED=true` in `.env` (default `false`). Each channel is configured by its env var in `.env.example`:

- Slack: `SLACK_ALERT_WEBHOOK_URL` / `SLACK_ALERT_CHANNEL`
- Telegram: `TELEGRAM_ALERT_BOT_TOKEN` / `TELEGRAM_ALERT_CHANNEL_ID`
- Email: `SMTP_HOST` plus the `EMAIL_ALERT_TO` recipient
- Pushover: `PUSHOVER_API_TOKEN` + `PUSHOVER_USER_KEY`
- Generic: `WEBHOOK_URL`

The daily summary is scheduled by `ALERT_SUMMARY_ENABLED` (default true), `ALERT_SUMMARY_HOUR`, and `ALERT_SUMMARY_TIMEZONE`.

**Verify:** `POST /notifications/test` on the pipeline (`portal/platform/inference/router/handlers.py`) fires a real test alert plus a summary with live request counts, and reports the per-channel configured state. It answers 503 when the dispatcher is disabled.

### Why

Alerting lives in the pipeline process rather than a separate daemon so it shares the request telemetry it reports on — the daily summary needs live counters, so it reads them from the same memory the router writes. Channel configuration is pure env plumbing, which keeps notification support out of Open WebUI and lets an operator add a channel without a rebuild.
<!-- /WIKI:GENERATED -->

---

## Shared Workspace

<!-- WIKI:GENERATED unit=unit-HOWTO-shared-workspace -->
**What:** A single host directory that all Portal 5 services read from and write to. Files dropped in OWUI chat, MCP-generated outputs, and host-native script outputs all live here, eliminating cross-service file-bridging friction.

**Where:** `AI_OUTPUT_DIR` in `.env` (default `~/AI_Output`). Containers see it mounted at `/workspace` with `WORKSPACE_DIR=/workspace` (docker-compose volumes), and Open WebUI's uploads bind-mount `${AI_OUTPUT_DIR}/uploads` to `/app/backend/data/uploads`. Path resolution lives in `portal/platform/mcp_host/workspace.py`: `WORKSPACE_DIR` → `AI_OUTPUT_DIR` → `/workspace` → `~/AI_Output`.

**Layout:**
```
~/AI_Output/
├── uploads/                ← Files dropped in OWUI chat
└── generated/
    ├── transcripts/        ← Diarized transcripts (mlx-transcribe, whisper)
    ├── documents/          ← Word/Excel/PowerPoint (documents MCP)
    ├── images/             ← MFLUX image outputs
    ├── videos/             ← Retained archival video-output category
    ├── music/              ← Music MCP outputs
    └── speech/             ← TTS outputs
```
`_VALID_CATEGORIES` in `workspace.py` also admits `models3d` (CAD render output).

**Initialize:**
```bash
./launch.sh workspace-init
```
(Run automatically on first `./launch.sh up` — the `up` case creates the tree.)

**Inspect:**
```bash
./launch.sh workspace-status     # File counts and sizes per category (cli workspace status)
./launch.sh workspace-show       # Resolved paths (host vs container)
```

**Clean (retention, opt-in per category):**
```bash
./launch.sh workspace-clean                            # Dry run — per-category stale listing
./launch.sh workspace-clean --category speech --apply  # Delete stale files in one category
```
Ages live in `config/workspace_retention.yaml` (`<int><s|m|h|d|w>` or `never`); `uploads/` and any category set to `never` are never touched.

**Use from MCP code (new modules):**
```python
from portal.platform.mcp_host import get_uploads_dir, get_generated_dir, resolve_upload_path
```

### Why

A single shared root with category subdirectories is the interface contract between services that otherwise have no shared filesystem understanding: a document MCP writes `generated/documents/`, the host user finds it in `~/AI_Output/`, and OWUI uploads land in `uploads/` for every service to read. Centralizing the paths in `mcp_host/workspace.py` means a future remap — a different mount point or drive — is one configuration change instead of a repo-wide search-and-replace.
<!-- /WIKI:GENERATED -->

---

## 19. Backup & Restore

<!-- WIKI:GENERATED unit=unit-HOWTO-19-backup-restore -->
Backup and restore are implemented in `scripts/lib/backup.sh`.

```bash
./launch.sh backup                # Save all data to ./backups/ (or pass an output dir)
./launch.sh restore <backup-dir>  # Restore from a backup directory
```

`_launch_backup` creates a timestamped directory `portal5_backup_<timestamp>` under `./backups/` and fills it with `openwebui-data.tar.gz` (the Open WebUI data volume — users, chat history, settings), `grafana-data.tar.gz` (Grafana dashboards/datasources), a copy of `.env`, and copies of `config/` and `imports/`. `_launch_restore` prompts for confirmation, stops the stack, wipes and restores the two volumes from the tarballs, and copies `.env` back. Ollama model weights are NOT included — they live in the `ollama-models` volume, which neither backup nor restore touches; re-download them with `./launch.sh pull-models`.

### Why

Backup is scoped to small, generated state — OWUI data, Grafana, env, config — and deliberately excludes the large, reproducible Ollama weights that `pull-models` can always rebuild. A timestamped directory instead of a single tarball makes restores auditable and safe, and the confirmation prompt plus stack teardown in `_launch_restore` prevents restoring onto a live database.
<!-- /WIKI:GENERATED -->

---

## 20. Cluster Scaling

<!-- WIKI:GENERATED unit=unit-HOWTO-20-cluster-scaling -->
**What:** Add more machines to increase throughput — no pipeline code changes needed.

**How:** Cluster scaling is a `config/backends.yaml` edit (CLAUDE.md Rule 1). The file's `backends:` block lists backend groups (general, coding, security, reasoning, vision, creative); each backend declares a `type` (ollama) and a `url` — e.g. `http://192.168.1.102:11434` for a second Mac Studio running Ollama. `BackendRegistry` in `portal/platform/inference/cluster_backends.py` loads this file at startup (resolving the path across container `/app/config/backends.yaml`, local dev, and CI), expands `${OLLAMA_URL}`-style env refs, and health-checks each backend. After editing, restart the pipeline container so the registry re-reads the file. Never edit the generated `workspace_routing` block — `sync-config` owns it.

The full scale-out walkthrough is `docs/CLUSTER_SCALE.md` (single Mac through a 12-node cluster).

### Why

Capacity is treated as data, not architecture: because the router only knows backends through the registry, adding a node is a YAML edit plus a restart. Keeping `workspace_routing` generated while `backends:` stays hand-edited preserves the two jobs — routing intent belongs to the workspaces, hardware topology belongs to the operator — so the scaling surface is exactly the file the operator already owns.
<!-- /WIKI:GENERATED -->

---

## 21. Remote API Access (Pipeline at :9099)

<!-- WIKI:GENERATED unit=unit-HOWTO-21-remote-api-access-pipeline-at-9099 -->
**What:** The Portal Pipeline exposes an OpenAI-compatible HTTP API on port 9099. Any tool that accepts a custom OpenAI base URL can connect directly — no Open WebUI required.

**Endpoints** (`portal/platform/inference/router/app.py`):

- `GET /v1/models` — `list_models`, workspaces + IDE-curated persona entries
- `POST /v1/chat/completions` — `chat_completions`, streaming included
- `POST /v1/embeddings` — OpenAI-compatible embeddings forwarded to the configured platform
  embedder (EmbeddingGemma 2); raw passthrough, bounded batch/input, typed errors
- `POST /v1/messages` — Anthropic-compatible message passthrough
- `GET /v1/backends` — registry health
- `GET /v1/tools` — `list_registered_tools`, the tool names the registry currently serves
  (read-only, no refresh: an MCP that failed discovery is absent while config still names it)
- `GET /health` — liveness, plus `build_sha` / `build_dirty`: the commit the running image was built
  from and how many uncommitted changes under `portal/` it included (0 is clean, -1 unknown)
- `POST /ollama/api/chat`, `/generate`, `/embed` — authenticated, native Ollama requests; inference calls pass through the host-memory guard
- `GET /ollama/api/ps`, `/tags`, `POST /ollama/api/show` — authenticated read-only Ollama probes

**Auth:** requests need `Authorization: Bearer ${PIPELINE_API_KEY}`; `PIPELINE_API_KEY` is in `.env` (auto-generated on first `./launch.sh up`). Open WebUI itself connects this way: `OPENAI_API_BASE_URL=http://portal-pipeline:9099/v1` in `deploy/portal-5/docker-compose.yml`. The port maps to `0.0.0.0:9099:9099`, so remote clients can reach it if the host is reachable.

**Verify:**
```bash
curl http://localhost:9099/health
curl http://localhost:9099/v1/models -H "Authorization: Bearer ${PIPELINE_API_KEY}"
```

### Why

Exposing the same router as a plain HTTP API is what lets Open WebUI, the Telegram and Slack bots, IDE pickers, and arbitrary scripts all share one routing brain. Because auth is a single shared bearer key rather than per-client state, any consumer can point its OpenAI client at the pipeline and inherit workspace routing, persona handling, and tool dispatch without knowing any of it.
<!-- /WIKI:GENERATED -->

---

## 22. MLX Acceleration (Apple Silicon) — RETIRED

<!-- WIKI:GENERATED unit=unit-HOWTO-22-mlx-acceleration-apple-silicon-retired -->
**Retired (commit 75c24a9).** The MLX inference proxy was removed; all chat inference now runs through Ollama (port 11434) with its native MLX Metal backend on Apple Silicon. This is a standing decision, not a gap: Ollama 0.32.4+ carries the Metal-residency fix that keeps pinned router and inference models loaded together, reaching parity with standalone `mlx_lm` throughput while removing the dual-stack operational overhead. The Ollama-only inference tier is recorded in `config/backends.yaml` (every backend is `type: ollama`) and enforced as a project rule; see the MLX notes in `KNOWN_LIMITATIONS.md`.

The MLX speech (port 8918), transcription (port 8924), and VL reranking (port 8942) servers documented elsewhere in this guide are unaffected and remain in use — MLX is not gone from the project, only from chat inference. `COMPUTE_BACKEND=mps` in `.env.example` records the Apple Silicon Metal target.

### Why

Retiring the proxy kept one inference tier instead of two, which removed a whole class of admission-control and thread-patch maintenance at the cost of a hardware-accelerated fallback that no longer outperformed the native path. The distinction matters for future work: a regression in Ollama Metal performance is a reason to revisit, not evidence that the retired proxy should return, and the audio and retrieval runtimes legitimately keep using MLX.
<!-- /WIKI:GENERATED -->

---

## 23. Metrics & Monitoring

<!-- WIKI:GENERATED unit=unit-HOWTO-23-metrics-monitoring -->
**What:** Prometheus metrics collection and Grafana dashboards for the pipeline.

**How:** The pipeline exposes Prometheus-compatible metrics at `GET /metrics` (`metrics` in `portal/platform/inference/router/handlers.py` — intentionally unauthenticated so Prometheus can scrape it). The `prometheus` service scrapes on port 9090 using `config/prometheus/prometheus.yml`, and the `grafana` service serves on port 3000 with dashboards and datasources provisioned from `config/grafana/dashboards` and `config/grafana/datasources` (both defined in `deploy/portal-5/docker-compose.yml`). Grafana login is `admin` / `GRAFANA_PASSWORD` from `.env`. Both are part of the default `./launch.sh up` stack.

Exporting a dashboard or panel as PNG/PDF (Share → Export as image / PDF) renders through the `grafana-image-renderer` sidecar defined next to `grafana` in `deploy/portal-5/docker-compose.yml` — a compose-internal service with no host port that shares the `GRAFANA_RENDERER_TOKEN` secret with Grafana (override it in `.env`; Grafana 13 requires a non-default renderer token).

The Overview dashboard's "how much" panels read `increase(...[$__range])` rather than raw counters, because the worker processes share one Prometheus multiprocess directory and counters restart with each container start; `metrics_state.json` remains the daily-digest contract and is deliberately not restored into Prometheus. Engine calls that are not user traffic — the intent router, startup warmups, and the tool preselector — are recorded under `internal-*` workspace labels (`internal-router`, `internal-warmup`, `internal-preselect`): counted in Prometheus, but excluded from the Overview's user-traffic panels by `workspace!~"internal-.*"` and from the daily-summary timing accumulators. Council reviewer and synthesis calls and non-stream chain hops reach the by-model and token counters like any other engine call.

**Inspect:**
```bash
./launch.sh status
curl http://localhost:9090/-/healthy
curl http://localhost:9099/metrics
```

The speed panels read token-weighted counters. `portal_decode_tokens_total` and `portal_decode_seconds_total` count every generated token over model decode time: Ollama `eval_count` / `eval_duration` when the engine reports them (`source="engine"`), otherwise a caller-supplied `decode_seconds` (`source="measured"`). They do not fall back to wall clock; a request with tokens but no decode time increments `portal_tps_unmeasured_total` and is left out of the ratio. `portal_answer_tokens_total` and `portal_answer_seconds_total` count only visible-answer rows with at least 32 answer tokens and a supplied answer split. The shared `MIN_ANSWER_TOKENS_FOR_RATE = 32` threshold avoids answer-rate noise from short, bursty generations; shorter answers remain in decode and TTFT metrics but not the answer-rate counters or daily answer-rate totals. `portal_ttft_seconds` is the time from request to the first generated token. Grafana divides five-minute rates, `sum by(model) (rate(portal_decode_tokens_total[5m])) / sum by(model) (rate(portal_decode_seconds_total[5m]))`, and the same shape for the answer counters and for workspace. TTFT panels use `histogram_quantile` on `portal_ttft_seconds_bucket`. `portal_tokens_per_second` is deprecated for one release: it is a per-request rate and can still fall back to wall clock.

### Why

Observability is kept out of Open WebUI and out of the pipeline's code: the router only emits Prometheus text, and dashboards live as provisioned files under `config/grafana/`. That makes metrics reproducible from git — there are no click-configured panels to lose — and lets an operator point any Prometheus-compatible stack at the pipeline without changing Portal itself.
<!-- /WIKI:GENERATED -->

---

## Quick Reference: All CLI Commands

<!-- WIKI:GENERATED unit=unit-HOWTO-quick-reference-cli-commands -->
All commands below are the actual `case` branches in `launch.sh` (or dispatch into `python3 -m portal.platform.inference.cli`).

### Start / stop
./launch.sh up              # Start everything (first run bootstraps .env + secrets + workspace)
./launch.sh down            # Stop (data preserved)
./launch.sh status          # Check service health

### Test everything is working
./launch.sh test            # Live smoke tests against the running stack (cli smoke)

### Pull specialized models (security, coding, reasoning -- 30-90 min)
./launch.sh pull-models     # cli models pull

### MLX native services (Apple Silicon)
./launch.sh start-speech    # Start MLX speech server (:8918) — idempotent, reports if running
./launch.sh stop-speech     # Stop MLX speech server
./launch.sh start-transcribe  # Start mlx-transcribe (:8924)
./launch.sh stop-transcribe   # Stop mlx-transcribe
./launch.sh pull-asr-models   # Fetch/verify MLX ASR weights (:8924 Parakeet+Sortformer, :8918 Qwen3-ASR); idempotent

### User management
./launch.sh add-user alice@example.com "Alice Smith"   # optional third arg: user|admin|pending role
./launch.sh list-users

### Enable messaging channels (requires tokens in .env)
./launch.sh up-telegram     # Start Telegram bot (compose --profile telegram)
./launch.sh up-slack        # Start Slack bot (requires SLACK_BOT_TOKEN + SLACK_APP_TOKEN)
./launch.sh up-channels     # Start both

### Backup and restore
./launch.sh backup          # Save to ./backups/portal5_backup_<timestamp>/
./launch.sh restore <dir>   # Restore from a backup directory (not a single file; prompts first)

### Seeding
./launch.sh seed            # Upsert Portal presets in place (workspaces + personas)
./launch.sh reseed          # Delete and recreate Portal presets (FORCE_RESEED=true)

### Update (single command: git pull + rebuild + model refresh + re-seed)
./launch.sh update                  # cli update — full pass
./launch.sh update --skip-models    # Skip the Ollama model refresh (faster)
./launch.sh update --models-only    # Only refresh models

### Cleanup
./launch.sh clean           # Stop + wipe Open WebUI data (keeps Ollama model weights)
./launch.sh clean-all       # Stop + wipe everything including models
./launch.sh rebuild         # Rebuild portal-pipeline + MCP images, restart
### Weekly auto-rebuild (Sun 05:47, launchd com.portal5.weekly-rebuild): scripts/weekly_rebuild.py

### Workspace
./launch.sh workspace-init     # Create shared workspace tree (uploads, generated/*)
./launch.sh workspace-status   # File counts and sizes per category
./launch.sh workspace-show     # Resolved paths (host vs container)
./launch.sh workspace-clean    # Dry-run (default) or --apply retention cleanup of generated/*

#### Why

This surface is deliberately a thin shell over `launch.sh` cases and the typed CLI, so every command has one implementation and the usage text in the `*)` branch stays the reference. Commands that need real logic — `pull-models`, `update`, `test`, workspace — delegate to `portal.platform.inference.cli`, keeping the shell file declarative and testable instead of growing bespoke logic in bash.
<!-- /WIKI:GENERATED -->

---

## Generate and Embed Media in Documents

<!-- WIKI:GENERATED unit=unit-HOWTO-embed-media-in-documents -->
**What:** Embed a generated image into a Word or PowerPoint document.

**How:** Generate an image with the enabled media tool and use its published Open WebUI URL as `image_url` in `prepare_embed_image`. Pass the returned object in `create_word_document(images=[...])` or in a PowerPoint slide's `images` list. Remote images must use public HTTPS URLs; private and local network addresses are rejected. Local images may be referenced only from the configured document output directory. Use `also_pdf=true` for a second PDF result when LibreOffice is installed on the MCP host.

### Why

Images are passed by reference rather than embedded as raw bytes so the document MCP never depends on the image engine that produced them: a model can generate with whatever media tool a workspace grants and hand the published URL to the document tool without the two sharing a filesystem contract. Enforcing public HTTPS for remote sources keeps the embed path free of SSRF, and `also_pdf` makes the PDF variant a second rendering of the same object rather than a separate pipeline.
<!-- /WIKI:GENERATED -->

---

## Adding New Capabilities

<!-- WIKI:GENERATED unit=unit-HOWTO-adding-new-capabilities -->
### Adding new capabilities

Checklists for extending Portal 5 with a new MCP tool server, persona, workspace routing tier, or cluster node.

#### New MCP Tool Server
1. Create `portal/modules/<discipline>/tools/<name>_mcp.py`, or for a
   platform-owned server use `portal/platform/<area>/` (e.g. `memory` at
   `portal/platform/memory/`) — the `module:` tag on the fleet entry is
   what assigns ownership (see CLAUDE.md Rule 6).
2. Add the service to `deploy/portal-5/docker-compose.yml` on an unused port (Rule 7).
3. Add the server to `config/portal.yaml` under `mcp_fleet:` with the canonical `id`, `name`, `port`, and flags.
4. Run `./launch.sh sync-config` — regenerates `.mcp.json` and the OWUI workspace presets.
   `config/owui_tool_servers.yaml` maps registered tool names to Open WebUI server ids.
5. Add tool JSON to `imports/openwebui/tools/portal_<name>.json`.
6. `openwebui_init.py` registers tool servers from the fleet-derived `.mcp.json` automatically.
7. Query current derived facts through the wiki MCP. Edit authored units
   directly; run `uv run portal docs build` separately when generated docs
   need to be refreshed for a release.

#### New Persona
1. Create `config/personas/<slug>.yaml` with: `name`, `slug`, `module`, `workspace_model`, `category`, and one of `system_prompt`/`prompt_template`.
2. `openwebui_init.py` creates the Open WebUI model preset on next seed.
3. No other changes needed.
4. Query `unit-fact-persona-roster` through the wiki MCP when a current derived
   view is needed; it is computed from the live persona files on demand.

#### New Workspace Routing Tier
1. Add the workspace entry to `config/portal.yaml` under `workspaces:`.
2. Run `./launch.sh sync-config` — regenerates `backends.yaml workspace_routing`, OWUI preset JSON, and `.mcp.json`.
3. Verify: `python3 -m pytest tests/unit/test_generated_artifacts_fresh.py -q`.
4. Do NOT hand-edit `backends.yaml workspace_routing` or `imports/openwebui/workspaces/` — those are generated.
5. Query the relevant `unit-fact-*` through the wiki MCP when a current derived
   view is needed.

#### New Cluster Node
1. Edit `config/backends.yaml` — add backend entry, assign to group.
2. `docker compose restart portal-pipeline`.
3. Done. No code changes.
4. Query the relevant `unit-fact-*` through the wiki MCP when a current derived
   view is needed.

#### Why

These four checklists share one rule: every capability lands as a config
edit plus a regeneration step, never as scattered hand-edits to derived
files. `config/portal.yaml` is the single source for workspaces and the
MCP fleet, `config/backends.yaml` is the single source for backends and
groups, and `sync-config` mechanically rewrites `workspace_routing`,
`.mcp.json`, and the OWUI presets from them. Fact units are computed on demand
by the wiki MCP, and docs are built separately with `portal docs build` when
needed. The cluster-node checklist is intentionally the shortest because a
backend entry is just data under Rule 1.
<!-- /WIKI:GENERATED -->

---

## Discovery with Fact-Units

<!-- WIKI:GENERATED unit=unit-HOWTO-discovery-with-fact-units -->
### Discovery with fact-units

Authored knowledge units under `portal_wiki/canonical/` are the source of
truth for durable guidance. Fact units (`unit-fact-*`) are computed on demand
by the wiki MCP from live config, code, and probes; their content is not stored
in the canonical directory. `sync-config` writes runtime artifacts only.
Generated docs are refreshed separately with `portal docs build` when needed.

#### Order of operations
1. Use `wiki_search` / `wiki_explain` to find the relevant canonical unit.
2. Edit that unit for authored knowledge, or edit the governing config or code
   that supplies a computed fact.
3. Query `unit-fact-*` through `wiki_get_unit` or `wiki_search` for current
   computed values. Run `portal docs build` separately when generated docs need
   to be refreshed.
4. Treat `sources:` as provenance and navigation. They must resolve, but they do
   not reverse authority from the canonical unit back into a rendered document.

#### Trust tiers
- **Fact-units** (`unit-fact-*`) — computed from governing config, code, and
  probes on each wiki MCP request; not persisted in the canonical store.
- **WHY / HOWTO units** — authored canonical intent and operating guidance.
- **Rendered documents** — projections only; direct edits are reserved for
  bounded human-owned fences and marker placement.

#### The tool-reachability pair
- `unit-fact-tool-authorizations` — what each workspace exposes (the `tools:` whitelist).
- `unit-fact-tool-registry` — what each MCP server registers (`@mcp.tool()` defs).
A tool present in the registry but absent from a workspace's authorizations is a reachability gap;
a `!` in the authorizations unit is an authorized tool with no registry match (a bug).

#### Why

Discovery is routed through fact units because their content is computed
from live config and code by `seed_facts.py` when `wiki_get_unit` or
`wiki_search` is called. The MCP overlays those computed units over authored
canonical units; no persisted fact snapshot or `sync-config` freshness gate is
involved. Start with the wiki tools to get the current derived view and its
sources, then inspect the governing files when implementation detail matters.
<!-- /WIKI:GENERATED -->

---

## Media Memory and Launch Order

<!-- WIKI:GENERATED unit=unit-HOWTO-media-memory-and-launch-order -->
### Media memory and launch order

The MLX media generators (MFLUX image :8933, video-mlx :8935, music
:8912 — ACE-Step 1.5 XL-Turbo primary, MiniMax-Music3 8-bit fallback) and Ollama share the same 64GB unified-memory pool on Apple Silicon,
with **no cross-engine backpressure**: Ollama's `OLLAMA_MAX_LOADED_MODELS` /
`OLLAMA_MEMORY_LIMIT` do not govern the MLX generators, and the retired
MLX-proxy admission gate (`75c24a9`) never covered media backends either. See
`unit-fact-media-memory-budget` for per-backend GB estimates.

#### The guard

Each media generation job passes a `mflux:*` / `video_mlx:*` / `music:*` key
through the Tier-1 pre-flight admission check
(`portal/modules/media/tools/_admission.py`, `admit()`) before it starts. The
check compares the model's measured peak plus a headroom margin against a
live free-memory snapshot (`vm_stat` on macOS) and returns a structured,
retryable refusal rather than letting the job OOM the box. Video keys are
size-aware (`video_mlx:ltx-2.5-q4-512` measured vs `-704` estimated). Before
refusing, the check asks the Pipeline's load guard to evict idle LLM
residents (`POST /admin/reclaim-idle`) and re-samples free memory. It fails
open when free memory can't be measured.

#### Safe co-residency matrix

| Active combination | Safe? | Why |
|---|---|---|
| Ollama small/medium model (<20GB) + MFLUX flux2-klein (~18GB) | Usually | Admission still checks current free memory plus headroom, and asks the Pipeline to evict idle residents first |
| Ollama large model (30GB+) + MFLUX qwen-2.1 (~26GB) | Marginal or refused | Unload the Ollama model first (`ollama stop <model>`) |
| Any Ollama model + video-mlx (LTX-2.5, 18–25GB by resolution; Wan2.2-5B ~23GB) | Marginal | Video is thermally heavy (`unit-fact-module-states`); run it with the box otherwise quiet |

#### Launch order (until a Tier 2 cross-engine broker exists)

1. Before a large media job, check what's loaded: `curl localhost:11434/api/ps`
   (Ollama) and the target backend's estimated GB (`unit-fact-media-memory-budget`).
2. If a large Ollama model is loaded and the media job is also large, unload the
   Ollama model first (`ollama stop <model>`) or wait for `KEEP_ALIVE` to expire.
3. The MLX generation servers release memory between jobs — if a job is refused,
   wait a few minutes and retry rather than restarting the service.
4. The Tier-1 check cannot see what Ollama or another in-flight job will use
   beyond the free-memory snapshot at admission time, so steps 1–2 still matter.

#### Why

This guidance exists because the MLX media generators and Ollama share one
unified-memory pool with no cross-engine broker, so a large media job can OOM a
system that looks idle to either stack alone. The co-residency matrix and
launch-order steps are grounded in the per-backend peak estimates in
`portal/modules/media/tools/_admission.py` (mirrored from
`unit-fact-media-memory-budget`) and the remediation strings that check returns
in its structured refusal — verifiable against the admission code rather than
operator folklore, and due for revisiting the day a Tier 2 broker exists.
<!-- /WIKI:GENERATED -->
