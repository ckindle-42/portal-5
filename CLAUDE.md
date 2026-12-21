# CLAUDE.md — Claude Code Guidelines for Portal 5

**Project:** Portal 5 — Open WebUI Intelligence Layer · **Repository:** https://github.com/ckindle-42/portal-5 · **Version:** 8.0.0

## What Portal 5 Is

An Open WebUI enhancement layer, not a replacement web stack. It extends Open WebUI through its Pipeline server (:9099) and MCP Tool Servers: a local AI platform for text, code, security, images, music, documents, voice — all on your hardware, one interface. Image generation is MLX-native (MFLUX, host layer); video generation is MLX-native (ltx-2-mlx); music generation is MLX-native (ACE-Step). Each sits behind its own module toggle in `config/portal.yaml`, and the generation engines are separate host installs (`./launch.sh install-mflux` / `install-video-mlx` / `install-music`).

**Architecture:** Open WebUI → Portal Pipeline (:9099) → oMLX (:8085) or Ollama (:11434) → local models. MCP servers (:8912–8951) provide tools (documents, code sandbox, TTS, research, memory, RAG, browser, proxmox, pipeline introspection, MLX image/video generation, diagrams, git, unifi, and specialist lanes).
**Inference:** Two host-native engines behind one Pipeline — **oMLX** (MLX checkpoints, :8085) and **Ollama** (GGUF, :11434), each serving its own backend groups in `config/backends.yaml`; an oMLX-served workspace falls back to its Ollama GGUF tag so a user always gets an answer. Versions are kept current by `scripts/engine_autoupdate.py` behind the engine contract check. The old MLX proxy is retired (`75c24a9`); other MLX services are speech (:8918), transcription (:8924) and the Qwen3-VL reranker (:8942); EmbeddingGemma 2 (:8946, sentence-transformers) is the platform's single embedder (memory, Open WebUI RAG, RAG/compliance retrieval, Bully). The legacy :8917 embedder is retired. Host-native, not Docker.

**Core values:** Privacy-first, fully local, zero cloud dependencies, launch in one command.

## What Portal 5 Is NOT

- A web chat interface, auth system, RAG/knowledge base, or metrics stack — Open WebUI handles those
- Cloud inference (OpenRouter, Anthropic API, etc.) or external agent frameworks (LangChain, LlamaIndex)
- Anything requiring accounts/API keys beyond `.env.example`

## Working Style

**Think before coding.** State assumptions; surface tradeoffs; decide what the data or the brief can settle, and ask only when neither can. Check `KNOWN_LIMITATIONS.md` and lead discovery from `docs/` and `docs/generated/REFERENCE.md` before cold-grepping.
**Simplicity first.** Minimum code that solves the problem. Nothing speculative, no unrequested flexibility.
**Surgical changes.** Touch only what you must. Every changed line traces to the task. Remove imports/variables your change made unused; mention pre-existing dead code, don't delete it.
**Goal-driven.** Define success criteria, loop until verified. Verification ladder: per-commit gate `uv run pytest tests/unit/ -q && uv run ruff check . && uv run ruff format --check .`, final gate `bash scripts/ci_local.sh`, live streaming gate `./scripts/smoke_stream.sh`, doc reconciliation (Rule 12).

**Live against the system — never synthetic, never a test. This governs everything.** Any claim
that something works, is fixed, is fast enough, or is better is made by exercising the running
system and reading what it actually did: Open WebUI → Pipeline → engine for inference, real lab
telemetry through the real review service for security, the real store and corpus for compliance,
the real service over real HTTP for a service change. **A passing test is not evidence.** The
suites are a merge gate and a regression net — mandatory, and never the proof. Neither is a
simulation, a fabricated document, a generated fixture, a hand-built record shape, or a mocked
dependency, however green. Corollaries: a result whose setup was not proven live does not count;
rows graded by a format-only check are not rows; a fix is not fixed until the live system shows
it fixed, which means restarting the service that holds the old code and re-reading the receipt;
"could not be tested live" is a finding to report, never a licence to substitute something else.
Anything measured offline is a hypothesis until the live run agrees. **Running it against the
system is what finds the real bugs** — every defect worth fixing here surfaced the first time
something ran for real, while the synthetic path stayed green.

**Name the verification level you actually exercised; never overclaim it.** Component (direct
function/CLI), service (MCP endpoint), orchestration (Pipeline direct), application (Open WebUI API
through the normal configured path), and end-user workflow (the actual Open WebUI UI via
browser/Playwright, natural language, no forced tool calls or privileged answers) are distinct.
"End-to-end", "operational", and "live-verified" are only honest when the relevant end-to-end user
path was actually exercised. A Security-investigator capability claim requires the intended user
path (application/end-user), not a direct `evidence.hunt`/`engine.investigate` call — those are
component-level diagnosis, and a manually seeded lead is not autonomous discovery. Use CLI/direct
Python for rapid diagnosis, then prove product-facing corrections through the product. Low-level
ingestion/engineering changes use proportionate verification. (Operator, 2026-12-18.)

**Model evaluation additionally follows `docs/MODEL_SEAT_PROCESS.md`.** A measurement runs only when a named seat decision depends on it; the setup is proven live and judged by independent models before rows count; bugs seen are fixed and the run continues; "unproven — keep the incumbent" is a final answer. When the operator pushes back, remove scope — never answer with a new mechanism.

## Tech Stack

`uv` (not pip); `uv pip install -e ".[dev]"`; `uv run ruff check . --fix` / `uv run ruff format .`; `uv run mypy portal/` (strict); `uv run pytest tests/ -v --tb=short`; Python 3.11+; FastAPI + Pydantic v2, async; `./launch.sh up`; operator CLI `portal config show`.

**Always prefix `pytest`/`ruff`/`mypy` with `uv run` (or activate `.venv` in the SAME shell command, not a prior one).** A bare `pytest` on PATH can resolve to an unrelated Homebrew/global install (`/opt/homebrew/bin/pytest` on this machine) instead of the project's `.venv`, silently running against the wrong Python/site-packages and producing bogus collection errors. `source .venv/bin/activate` does not persist across separate tool-call shell invocations — each is a fresh shell — so activation-then-run in two steps is unreliable here; `uv run <cmd>` is the one form that's always correct.

## Architectural Ground Rules
### 1 — config/backends.yaml Is Sacred
Only file an operator edits to scale from 1 to 12 nodes. Never hardcode backend URLs in Python; all discovery flows through `BackendRegistry`.
### 2 — Never Modify Open WebUI Source
Extend via the Pipeline server, MCP Tool Servers, and Open WebUI Functions only.
### 3 — MCP Servers Are Independent Services
Standalone MCP SDK v2 servers; zero imports from `portal.platform.inference` or `portal_channels/`. They don't know each other.
### 4 — The Pipeline Is Stateless
`router_pipe.py` holds no conversation state (Open WebUI owns that). It persists operational metrics to `metrics_state.json` for telemetry only — never for routing.
### 5 — Personas Live in config/personas/
One YAML per persona (`name`, `slug`, `module`, `workspace_model`, `category`, and `system_prompt` or `prompt_template`). `openwebui_init.py` seeds them. The catalog lives at `config/personas/` — its size is derived from the files, never hardcoded in prose; the bench persona lives in `config/personas/bench/` and is not part of the production roster.
### 6 — Workspace and MCP Sources of Truth
Production workspaces and the MCP fleet live in `config/portal.yaml`; `module: eval` bench lanes live in `config/bench_workspaces.yaml` and merge into the workspace catalog only when eval is enabled or a bench/WFE harness asks. After any change run `./launch.sh sync-config` (idempotent). `config/portal.yaml` is baked into the Pipeline image (only `config/backends.yaml` is mounted), so a change needs `./launch.sh rebuild && ./launch.sh up` and a check inside the container (`docker exec portal5-pipeline grep -n <key> /app/config/portal.yaml`). Never hand-edit the derived files: `config/backends.yaml` `workspace_routing`, `.mcp.json`, `imports/openwebui/workspaces/*.json`, and `config/modules.generated.yaml`. Auto-routing: Layer 1 LLM intent classifier (default `gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M`), Layer 2 weighted keyword fallback.
### 7 — All Ports Are Reserved
8080 OWUI · 9099 Pipeline · 8912 music · 8913 documents · 8914 sandbox · 8915 whisper · 8916 TTS · 8918 MLX speech (host) · 8919 security · 8920 memory · 8921 RAG · 8922 research · 8923 browser · 8924 MLX transcribe · 8926 CAD · 8927 proxmox · 8928 pipeline MCP · 8929 MITRE · 8930 binresearch · 8931 wiki · 8932 detections · 8933 MFLUX image · 8934 vulnintel · 8935 video-mlx · 8936 ICS/OT · 8937 compliance · 8938 detection · 8939 data · 8940 OCR (opt-in) · 8941 netforensics · 8942 VL reranker (host) · 8943 security review (host) · 8946 EmbeddingGemma 2 platform embedder (host) · 8948 compliance eval store (host, WFE) · 8949 unifi (host) · 8950 git (host) · 8951 diagrams (host) · 8088 SearXNG · 11434 Ollama · 8085 oMLX (host) · 9090 Prometheus · 3000 Grafana. Enforced in `.env.example`. (Authoritative roster: `config/portal.yaml` `mcp_fleet` and `host_jobs`.)
### 8 — Inference Engines Are External: oMLX and Ollama
The Pipeline talks to engines over HTTP only. Never add `transformers` or `torch` to `portal/platform/inference/`. Model catalog + memory budgets in `config/backends.yaml`.
### 9 — The Dockerfile Split Is Intentional
`Dockerfile.pipeline` minimal (fastapi/uvicorn/httpx/pyyaml); `Dockerfile.mcp` heavier. Don't merge. Every Dockerfile is listed in `docs/generated/REFERENCE.md`.
### 10 — Git Discipline
Work happens on lane branches in worktrees; merges go through a separate merge worktree detached at `origin/main` (`git push origin HEAD:main`, with a long timeout for the pre-push hook), then `git pull --ff-only` in the live checkout. Never commit in the live checkout. `bash scripts/ci_local.sh` before every push; conventional commits; never force-push; never commit `.env`.
### 11 — Shared Workspace Is The Only Path For User Files
User files live at `${AI_OUTPUT_DIR}` (default `~/AI_Output/`), mounted at `/workspace`. Reads: `resolve_upload_path(file_id)`; writes: `get_generated_dir(category)` (categories: transcripts, documents, images, videos, music, speech). New Docker MCPs touching user files must mount `${AI_OUTPUT_DIR}:/workspace`.
### 12 — Docs Travel With The Work
Docs are explicit build artifacts. `uv run portal docs build` regenerates `docs/generated/REFERENCE.md` from config and code; never hand-edit it. `./launch.sh sync-config` writes runtime artifacts only; `portal config show` is the live inventory. Never hardcode counts/ports/check-letters in prose — point at the reference or the config.

`uv run portal docs check` fails when a current doc names a repo path, a `launch.sh` subcommand or a `Portal X.Y.Z` banner that does not exist. It runs in the pre-push report, not as a blocking gate; findings land in the dated JSON report under `${PORTAL_DATA_ROOT}/reports/validate_system/`.
### 13 — Fact-Units Are the Discovery Index
Before grepping, search `docs/` and `docs/generated/REFERENCE.md` (the `wiki` MCP's `wiki_search` / `wiki_get_unit` / `wiki_explain` read them). Verify every edit anchor `count==1` against HEAD before editing.

### 14 — Native Means arm64
Anything executed natively on the Mac host (binaries, wheels, `.so`) or in Docker on it (images built/pulled for `linux/arm64`) must be the ARM build; verify with `uname -m` / `platform.machine()` / `file` / `docker image inspect …Architecture`. x86_64 builds under Rosetta or emulation are not acceptable fallbacks — record a known limitation instead.

### 15 — Always Start/Stop/Rebuild Services Through `./launch.sh`
`./launch.sh up`, `./launch.sh down`, `./launch.sh rebuild` — NEVER bare `docker compose up/restart`. `launch.sh` propagates the host engine's memory-guard settings (`OMLX_PREFILL_SAFE_ZONE_RATIO`, `OMLX_MEMORY_GUARD_TIER`) into the pipeline container and validates host-engine wiring; bypassing it leaves the LoadGuard blind to oMLX's prefill-safe share and reclaim tier, which invalidates memory behavior and QAT runs (found live 2026-11-24: a bare `docker compose up` left both vars empty → mid-prefill 507 aborts and cross-engine `backend.failed` during sequential QAT swaps).

## Testing Rules

- **No new tests. We do it live, test and verify** (operator rule). Proof is the running system; test count and test lines never rise; change an existing test only where its contract changed.
- **Test floor: at most 5% of tracked lines** (operator rule, 2026-12-06). A test stays only if it guards that the base system is operational — boot/import, config and schema validation, service and engine contracts, the merge gates. Feature and module behaviour is proven live, never by a test; reduction lanes delete the rest and report any behaviour left without a live proof.
- `tests/unit/` must pass with no network, no real Ollama/OWUI/Docker; `tmp_path` for I/O; mock `httpx.AsyncClient`.
- `pytest portal` (module-tree suite) leaves real write-through artifacts in `portal/modules/security/core/field_journal/` and `results/checkpoints/` — after running it, `git checkout -- portal/modules/security/core/field_journal/_index.json` and `git clean` new dated entries before staging.
- **Pre-push and CI block only on:** the unit suite; ruff lint and format; gitleaks; the test-budget gate (`uv run python3 scripts/complexity_report.py --test-budget` — the test ratio must not rise above its recorded ratchet, hard cap 5% of tracked lines); the no-tracked-`coding_task/` check; the raw-run-output guard. At pre-commit the same checks that can run early do (gitleaks, ruff, the raw-run-output guard, the `coding_task/` check, the pytest unit suite), plus the `config/portal.yaml` schema validate that fires only when that file changes. Nothing else may refuse a commit, a push or a CI run. Everything else reports: the `validate-system` hook (`scripts/prepush_validate.sh` → `scripts/validate_system.py --skip-pytest`, checks in `scripts/validation/`) runs at **push** time over `portal/`, `config/`, `scripts/`, `deploy/` and `tests/`, prints its findings, writes the dated JSON report under `${PORTAL_DATA_ROOT}/reports/validate_system/`, and never fails the push. Install: `pip install pre-commit && pre-commit install && pre-commit install --hook-type pre-push`.
- **Before any testing/benchmark:** verify Docker images aren't stale vs HEAD (`docker images` vs `git log`); rebuild with `./launch.sh rebuild` if any portal image predates a relevant commit. Merge `portal/` changes before rebuilding — any `portal/` commit after a rebuild leaves the image stale for WFE rows.
- **Checkpoint backup — non-negotiable:** multi-hour bench/sweep checkpoints (e.g. `/tmp/agentic_blue_sweep.json`) must be `cp`-backed-up before ever being cleared or overwritten.
- **Streaming changes MUST run `./scripts/smoke_stream.sh` against the live stack** before commit — unit mocks can't catch dependency-contract mismatches.

## Zero-Setup Requirements

Every feature works from `./launch.sh up` (a bare `./launch.sh` with no args runs `up`). Dependencies installable via pip/apt in the Dockerfile or a Docker service; degrade gracefully, never crash.

## Do Not

- Add `OLLAMA_BASE_URL` directly to OWUI env (everything goes through portal-pipeline)
- Import `portal.platform.inference` from an MCP module or vice versa
- Store conversation state in the Pipeline
- Add system Python packages to `Dockerfile.pipeline`
- Hardcode model names in Python (they come from backends.yaml / persona YAMLs)
- Use `docker compose down -v` in scripts (nukes Ollama models)
- Commit `.env`; skip tests

## Known Limitations

See `KNOWN_LIMITATIONS.md` before adding tasks or filing issues — some items are documented limitations, not bugs.

## Reference Docs

`config/backends.yaml` · `config/personas/` · `docs/HOWTO.md` (speech, transcription) · `docs/MCP_DEV_TOOLING.md` · `docs/CLUSTER_SCALE.md` · `docs/ADMIN_GUIDE.md` · `docs/ALERTS.md` · `docs/TASK_WORKSPACE_FITNESS_EVAL_V1.md (governing: real-use workspace fitness evaluation; removals HELD until its Phases 0–4 complete and register v4 is issued) · docs/MODEL_FLEET_CLOSEOUT_20260906.CLOSEOUT.md` (authoritative final disposition register — every model identity is INTEGRATED, RETAINED_FOR_PURPOSE, or REMOVED_CLOSED; no pending category exists; `scripts/model_cleanup_audit.py` reports dispositions + cleanup exceptions from `docs/MODEL_FLEET_CLOSEOUT_20260906.tasks.json`).

## Docs and Retrieval

`docs/` is the written record: operator guides, the generated `docs/generated/REFERENCE.md`, and `docs/_archive/` (retired knowledge units and plans, kept for history and out of the search and gate path). Agents search it through the `wiki` MCP on port 8931 — `wiki_search` / `wiki_get_unit` / `wiki_explain` read `docs/`; the tool names are historical. CLAUDE.md is hand-authored.

