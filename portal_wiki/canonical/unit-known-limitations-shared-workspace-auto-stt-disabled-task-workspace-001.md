---
id: unit-known-limitations-shared-workspace-auto-stt-disabled-task-workspace-001
kind: what
title: "KNOWN_LIMITATIONS \u2014 Shared Workspace + Auto-STT Disabled (TASK-WORKSPACE-001)"
sources:
- type: code
  path: .env.example
- type: code
  path: deploy/portal-5/docker-compose.yml
- type: code
  path: launch.sh
- type: code
  path: scripts/lib/services.sh
- type: code
  path: config/workspace_retention.yaml
claims:
- probe: repo.path.exists
  path: .env.example
  equals: true
- probe: repo.path.exists
  path: config/workspace_retention.yaml
  equals: true
confidence: high
tags:
- docs
- verified-v1
---

- **ID**: TASK-WORKSPACE-001
- **Status**: OPEN. The shared workspace migration is incomplete: `mcp-documents` still writes `OUTPUT_DIR=/app/data/generated` while other MCPs use `WORKSPACE_DIR=/workspace`. `workspace-clean` now exists as a dry run with opt-in deletion, but retention is not scheduled. Voice input is wired to the MLX transcribe server (`OWUI_AUDIO_STT_ENGINE=openai` in `.env.example`), not left on the in-container engine.

- **Voice-input via microphone runs on Portal's ASR, not OWUI's local engine.** `OWUI_AUDIO_STT_ENGINE=openai` in `.env.example` (passed through by `deploy/portal-5/docker-compose.yml`) sends OWUI's mic and upload transcription to the MLX transcribe server on `host.docker.internal:8924/v1`, which replaces the in-container CPU faster-whisper "base". An empty value is not "off" — it selects that local engine. The ASR weights must be fetched once with `./launch.sh pull-asr-models` (the services run `HF_HUB_OFFLINE=1`); until then OWUI's STT call returns a `503` naming that command and everything else in OWUI keeps working. The global toggle is OWUI's only knob.
- **Existing MCPs not migrated to /workspace.** `mcp-documents` and `mcp-tts` in `deploy/portal-5/docker-compose.yml` write to `${AI_OUTPUT_DIR}` via `OUTPUT_DIR=/app/data/generated` (mounted flat), while newer MCPs (e.g. `mcp-whisper`) use `WORKSPACE_DIR=/workspace` with `/workspace/generated/<category>/` subpaths. Both layouts coexist; migration is opportunistic.
- **Permissions assume single-host deployment.** `launch.sh` and `scripts/lib/services.sh` apply `chmod -R 0775` to the workspace tree, which assumes operator-owned files and compatible Docker UIDs. Multi-tenant or hardened hosts need explicit UID mapping.
- **Retention is opt-in per category, not scheduled.** `config/workspace_retention.yaml` declares a per-category age (`<int><s|m|h|d|w>` or `never`); `./launch.sh workspace-clean` (cli `workspace clean`) lists stale `generated/<category>/` files as a dry run and only deletes with `--apply`. `uploads/` is never scanned, and nothing runs it on a schedule — `${AI_OUTPUT_DIR}` still grows between operator runs. Today only `generated/speech` (7d) opts in; every other category is `never`, and the legacy flat-root cleanup stays with `scripts/mlx-speech.py`.

## Why

The shared-workspace contract is the single path for user files, but the migration from flat `${AI_OUTPUT_DIR}` writes to the `/workspace/generated/<category>/` layout is still incomplete, so both layouts coexist and any code must handle both. `workspace-clean` now prunes eligible generated files on operator command, but there is no scheduler and most categories retain files indefinitely. Voice input is wired to Portal's own ASR rather than kept in-container: the MLX Parakeet server is the engine the transcription tools already use, so OWUI and the tools now share one engine and one model, and the only prerequisite is the one-time weight fetch. Permissive permissions are accepted because the deployment is single-host — each constraint is a deliberate, documented trade-off rather than an accident.
