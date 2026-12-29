#!/bin/bash
set -euo pipefail
PORTAL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_DIR="$PORTAL_ROOT/deploy/portal-5"
ENV_FILE="$PORTAL_ROOT/.env"


# ── Sourced libraries ─────────────────────────────────────────────────────────
# shellcheck source=scripts/lib/venv_preflight.sh
source "$PORTAL_ROOT/scripts/lib/venv_preflight.sh"
# shellcheck source=scripts/lib/util.sh
source "$PORTAL_ROOT/scripts/lib/util.sh"
export_proxmox_secret_mounts
# shellcheck source=scripts/lib/services.sh
source "$PORTAL_ROOT/scripts/lib/services.sh"
# shellcheck source=scripts/lib/lab.sh
source "$PORTAL_ROOT/scripts/lib/lab.sh"
# shellcheck source=scripts/lib/backup.sh
source "$PORTAL_ROOT/scripts/lib/backup.sh"
# shellcheck source=scripts/lib/users.sh
source "$PORTAL_ROOT/scripts/lib/users.sh"

# ── Worktree guard ────────────────────────────────────────────────────────────
# Only the live checkout may touch the stack (2026-11-20: a lane worktree's bare
# ./launch.sh ran `up` and destroyed the live stack). Read-only commands are
# allowed anywhere; everything else, including any future command, is refused
# from a lane worktree. A bare invocation resolves to `up`, so it is refused too.
case "${1:-up}" in
  help|-h|--help|status|logs|list-users|workspace-show|workspace-status|workspace-clean) ;;
  *) _portal_refuse_lane_worktree "${1:-up}" "$PORTAL_ROOT" ;;
esac

case "${1:-up}" in
  up)
    # Copy example if .env doesn't exist
    if [ ! -f "$ENV_FILE" ]; then
        cp "$PORTAL_ROOT/.env.example" "$ENV_FILE"
        echo "[portal-5] Created .env from .env.example"
    fi

    # Generate any secrets still set to CHANGEME
    bootstrap_secrets "$ENV_FILE"

    # A lock bump must reach the project venv before native services preflight
    # it. Sync only when the lock is ahead; a venv that is ahead is left as-is.
    _sync_venv_when_lock_ahead

    # TASK-WORKSPACE-001: ensure workspace exists before bind mounts go live
    WS="${AI_OUTPUT_DIR:-${HOME}/AI_Output}"
    if [ ! -d "${WS}/uploads" ] || [ ! -d "${WS}/generated/transcripts" ]; then
      echo "Initializing workspace structure..."
      mkdir -p "${WS}"/{uploads,generated/transcripts,generated/documents,generated/images,generated/videos,generated/music,generated/speech}
      chmod -R 0775 "${WS}" 2>/dev/null || true
    fi

    # Tear down any previously running Docker stack so ports are clean before we
    # start. Host-native jobs are NOT stopped here: they are reconciled
    # idempotently by _ensure_native_services → `module services --apply --kind
    # host`, which restarts only unhealthy services (2026-11-16 up-health gate).
    echo "[portal-5] Stopping any existing Portal 5 Docker services..."
    _do_down stack-only

    # Pull latest Docker images before bringing the stack up
    echo "[portal-5] Pulling latest Docker images..."
    cd "$COMPOSE_DIR"
    # Open WebUI is excluded: a pinned-release change is applied only behind the
    # data backup + health gate in scripts/image_security_update.py (daily job).
    docker compose pull $(docker compose config --services | grep -vx open-webui) \
      || echo "[portal-5] ⚠️  Some images could not be pulled — using cached versions."

    # oMLX memory guard tier (default balanced; operator can override via env/.env).
    _omlx_tier_source="default"
    desired_tier="${OMLX_MEMORY_GUARD_TIER:-}"
    if [ -n "$desired_tier" ]; then
      _omlx_tier_source="env"
    elif [ -f "$ENV_FILE" ]; then
      desired_tier="$( { grep -m1 '^OMLX_MEMORY_GUARD_TIER=' "$ENV_FILE" || true; } | cut -d= -f2- | sed 's/#.*//; s/["'"'"'[:space:]]//g')"
      if [ -n "$desired_tier" ]; then
        _omlx_tier_source="env file"
      fi
    fi
    desired_tier="${desired_tier:-balanced}"

    desired_ceiling="${OMLX_MEMORY_CUSTOM_CEILING_GB:-}"
    if [ -z "$desired_ceiling" ] && [ -f "$ENV_FILE" ]; then
      desired_ceiling="$( { grep -m1 '^OMLX_MEMORY_CUSTOM_CEILING_GB=' "$ENV_FILE" || true; } | cut -d= -f2- | sed 's/#.*//; s/["'"'"'[:space:]]//g')"
    fi

    if [ "$desired_tier" = "custom" ] && [ -n "$desired_ceiling" ]; then
      echo "[portal-5] Setting oMLX memory guard tier: custom (ceiling ${desired_ceiling}GB, source: ${_omlx_tier_source})"
      "$PORTAL_ROOT/.venv/bin/python" "$PORTAL_ROOT/scripts/omlx_memory_tier.py" custom --ceiling-gb "$desired_ceiling" \
        || echo "[portal-5] ⚠️  could not set the oMLX custom memory tier (ceiling ${desired_ceiling}GB)."
    else
      echo "[portal-5] Setting oMLX memory guard tier: ${desired_tier} (source: ${_omlx_tier_source})"
      "$PORTAL_ROOT/.venv/bin/python" "$PORTAL_ROOT/scripts/omlx_memory_tier.py" "$desired_tier" \
        || echo "[portal-5] ⚠️  could not set the oMLX ${desired_tier} memory tier."
    fi

    # The load guard admits an oMLX cold load only inside the engine's own
    # prefill-safe share of its ceiling (past it oMLX aborts mid-prefill, which no
    # fallback can recover), and caps an Ollama cold load at what leaves a loaded
    # seat that share. Read the engine's numbers here, so the guard uses them
    # instead of a copy.
    export_omlx_memory_settings

    # Auto-start native services first so _check_hardware sees them as running
    _ensure_native_services

    # Check hardware requirements (runs after native services are up)
    _check_hardware

    set -a; source "$ENV_FILE"; set +a

    # Validate required secrets — auto-repair any still set to CHANGEME
    # (handles interrupted first-run or manual .env edits that left placeholders)
    _repair=0
    for var in PIPELINE_API_KEY WEBUI_SECRET_KEY OPENWEBUI_ADMIN_PASSWORD SEARXNG_SECRET_KEY GRAFANA_PASSWORD; do
        val="${!var:-}"
        if [ -z "$val" ] || [ "$val" = "CHANGEME" ]; then
            _new_secret=$(generate_secret)
            # Write the new value directly into .env
            if grep -q "^${var}=" "$ENV_FILE"; then
                sed -i.bak "s|^${var}=.*|${var}=${_new_secret}|" "$ENV_FILE"
                rm -f "${ENV_FILE}.bak"
            else
                echo "${var}=${_new_secret}" >> "$ENV_FILE"
            fi
            echo "[portal-5] Repaired missing secret: $var"
            _repair=1
        fi
    done
    if [ "$_repair" -eq 1 ]; then
        # Re-source .env so the newly written values are in scope
        set -a; source "$ENV_FILE"; set +a
        echo "[portal-5] Secrets repaired. Continuing..."
    fi

    # Port pre-flight check (uses sourced env for port overrides)
    _check_ports

    # Ensure .env is in the compose directory (docker compose auto-loads .env from
    # the compose file's directory; symlink if not already there)
    if [ ! -f "$COMPOSE_DIR/.env" ]; then
        ln -s "$ENV_FILE" "$COMPOSE_DIR/.env"
        echo "[portal-5] Linked .env into compose directory"
    fi

    # Inject SEARXNG_SECRET_KEY into searxng settings.yml (SearXNG reads secret_key
    # from settings.yml, NOT from env vars — the env var comment in settings.yml was wrong)
    if [ -n "${SEARXNG_SECRET_KEY:-}" ] && [ -f "$PORTAL_ROOT/config/searxng/settings.yml" ]; then
        if grep -q "^  secret_key: REPLACE_ME_WITH_SEARXNG_SECRET_KEY" "$PORTAL_ROOT/config/searxng/settings.yml"; then
            sed -i.bak "s|^  secret_key: REPLACE_ME_WITH_SEARXNG_SECRET_KEY|  secret_key: ${SEARXNG_SECRET_KEY}|" \
                "$PORTAL_ROOT/config/searxng/settings.yml"
            rm -f "$PORTAL_ROOT/config/searxng/settings.yml.bak"
            echo "[portal-5] Injected SEARXNG_SECRET_KEY into settings.yml"
        fi
    fi

    # Derive WEBUI_LISTEN_ADDR from ENABLE_REMOTE_ACCESS (set in .env).
    # Default: localhost-only. Set ENABLE_REMOTE_ACCESS=true to expose on all interfaces.
    if [ "${ENABLE_REMOTE_ACCESS:-false}" = "true" ]; then
        export WEBUI_LISTEN_ADDR="0.0.0.0"
        echo "[portal-5] Remote access enabled — Open WebUI will listen on 0.0.0.0:8080"
    else
        export WEBUI_LISTEN_ADDR="127.0.0.1"
    fi

    # Persist WEBUI_LISTEN_ADDR to .env so that `docker compose up -d` and
    # `docker restart` invoked outside of launch.sh always pick up the correct
    # binding address.  Without this, any restart falls back to 127.0.0.1.
    if grep -q "^WEBUI_LISTEN_ADDR=" "$ENV_FILE" 2>/dev/null; then
        sed -i.bak "s|^WEBUI_LISTEN_ADDR=.*|WEBUI_LISTEN_ADDR=${WEBUI_LISTEN_ADDR}|" "$ENV_FILE"
        rm -f "${ENV_FILE}.bak"
    else
        echo "WEBUI_LISTEN_ADDR=${WEBUI_LISTEN_ADDR}" >> "$ENV_FILE"
    fi

    if [ -n "${PORTAL_PUBLIC_URL:-}" ]; then
        echo "[portal-5] Generated-file links use PORTAL_PUBLIC_URL=${PORTAL_PUBLIC_URL%/} via Open WebUI's files API"
        [ -z "${OWUI_API_KEY:-}" ] && echo "[portal-5]   WARNING: OWUI_API_KEY is not set — generators cannot publish files (Settings → Account → API Keys)"
    fi

    # Auto-detect channel profiles from .env tokens
    _PROFILES=""
    if [ -n "${TELEGRAM_BOT_TOKEN:-}" ]; then
        _PROFILES="$_PROFILES --profile telegram"
        echo "[portal-5] Telegram token configured — including Telegram bot"
    fi
    if [ -n "${SLACK_BOT_TOKEN:-}" ] && [ -n "${SLACK_APP_TOKEN:-}" ]; then
        _PROFILES="$_PROFILES --profile slack"
        echo "[portal-5] Slack tokens configured — including Slack bot"
    fi
    echo "[portal-5] Starting stack..."
    _setup_compose_logging_override
    cd "$COMPOSE_DIR"
    _compose_up_enabled "$_PROFILES"
    echo "[portal-5] Checking image freshness..."
    _check_image_freshness


    # Re-run openwebui-init so Portal presets converge to the repo. In-place upsert:
    # unchanged presets are not written; chat history and pins stay. First-run init
    # is the depends_on container. Retired personas are printed by the seeder.
    if docker compose ps open-webui 2>/dev/null | grep -q "(healthy)"; then
        echo "[portal-5] Syncing Portal presets to the repo..."
        docker compose run --rm openwebui-init &
    fi

    # Restore local sandbox executor images before their readiness gate.
    _ensure_sandbox_images
    _wait_up_health
    _disk_hygiene

    echo "[portal-5] Stack started."
    if [ "${ENABLE_REMOTE_ACCESS:-false}" = "true" ]; then
        echo "  Open WebUI:  http://$(hostname -f 2>/dev/null || hostname):8080  (remote access enabled)"
    else
        echo "  Open WebUI:  http://localhost:8080"
    fi
    echo "  SearXNG:     http://localhost:8088"
    echo "  Grafana:     http://localhost:3000  (admin / check .env)"
    echo "  Prometheus:  http://localhost:9090"
    ;;
   test)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli test "${@:2}"
    ;;
   route-sweep)
    # One real streamed turn per served production model id; run after every rebuild.
    # Only the key: .env's PIPELINE_URL is the container hostname, not the host's.
    PIPELINE_API_KEY="${PIPELINE_API_KEY:-$(grep -E '^PIPELINE_API_KEY=' "$ENV_FILE" | cut -d= -f2-)}" \
      PIPELINE_URL="${PORTAL_HOST_PIPELINE_URL:-http://localhost:9099}" \
      exec python3 "$PORTAL_ROOT/scripts/live_route_sweep.py" "${@:2}"
    ;;

  promptfoo)
    # Run LLM quality evaluations via Promptfoo against Portal 5 Ollama models
    # Usage: ./launch.sh promptfoo [area]   (area: coding|daily|reasoning|security|document|media|strategic|all)
    # Grading (llm-rubric) runs locally on ollama:chat:gemma4:26b-a4b-it-qat — no cloud API keys needed.
    set -a; source "$ENV_FILE" 2>/dev/null || true; set +a
    if command -v promptfoo >/dev/null 2>&1; then
        PF="promptfoo"
    elif command -v npx >/dev/null 2>&1; then
        PF="npx --yes promptfoo@latest"
    else
        echo "ERROR: promptfoo not found. Install: pip install promptfoo   (or: npm install -g promptfoo)"
        exit 1
    fi
    AREA="${2:-all}"
    echo "=== Portal 5 — Promptfoo LLM Quality Evaluations ($PF) ==="
    echo ""
    if [ "$AREA" = "all" ]; then
        for cfg in config/promptfoo/*_quality.yaml; do
            echo "--- Running: $cfg ---"
            $PF eval -c "$cfg" --no-cache -j 1
            echo ""
        done
    else
        CFG="config/promptfoo/${AREA}_quality.yaml"
        if [ -f "$CFG" ]; then
            $PF eval -c "$CFG" --no-cache -j 1
        else
            echo "ERROR: config not found: $CFG"
            echo "Available: coding, daily, reasoning, security, document, media, strategic, all"
            exit 1
        fi
    fi
    echo "=== Done. Run '$PF view' for interactive results ==="
    ;;

  up-telegram)
    # Start core stack + Telegram bot
    if [ -z "${TELEGRAM_BOT_TOKEN:-}" ]; then
        source "$ENV_FILE"
    fi
    if [ -z "${TELEGRAM_BOT_TOKEN:-}" ]; then
        echo "ERROR: TELEGRAM_BOT_TOKEN not set in .env"
        echo "  Get a token from @BotFather: https://t.me/BotFather"
        echo "  Then set TELEGRAM_BOT_TOKEN=... in .env"
        exit 1
    fi
    set -a; source "$ENV_FILE"; set +a
    if [ ! -f "$COMPOSE_DIR/.env" ]; then
        ln -s "$ENV_FILE" "$COMPOSE_DIR/.env"
    fi
    _setup_compose_logging_override
    cd "$COMPOSE_DIR"
    docker compose --profile telegram up -d
    echo "[portal-5] Stack + Telegram started"
    echo "  Send /start to your bot to verify it's working"
    ;;

  up-slack)
    # Start core stack + Slack bot
    source "$ENV_FILE" 2>/dev/null || true
    set -a; source "$ENV_FILE"; set +a
    for var in SLACK_BOT_TOKEN SLACK_APP_TOKEN; do
        val="${!var:-}"
        if [ -z "$val" ]; then
            echo "ERROR: $var not set in .env"
            echo "  Create at: https://api.slack.com/apps"
            echo "  Enable Socket Mode and create an App-Level Token (xapp-...)"
            exit 1
        fi
    done
    if [ ! -f "$COMPOSE_DIR/.env" ]; then
        ln -s "$ENV_FILE" "$COMPOSE_DIR/.env"
    fi
    _setup_compose_logging_override
    cd "$COMPOSE_DIR"
    docker compose --profile slack up -d
    echo "[portal-5] Stack + Slack started"
    echo "  Mention @portal in any channel to verify"
    ;;

  up-channels)
    # Start core stack + both Telegram and Slack
    set -a; source "$ENV_FILE"; set +a
    if [ ! -f "$COMPOSE_DIR/.env" ]; then
        ln -s "$ENV_FILE" "$COMPOSE_DIR/.env"
    fi
    _setup_compose_logging_override
    cd "$COMPOSE_DIR"
    docker compose --profile telegram --profile slack up -d
    echo "[portal-5] Stack + all channels started"
    ;;


  lab-up)
    _launch_lab_up
    ;;

  lab-down)
    _launch_lab_down
    ;;

  lab-status)
    _launch_lab_status
    ;;

  prune)
    # Remove unused Docker resources to reclaim disk space.
    # Removes: dangling images, stopped containers, unused networks, superseded
    #   Portal images, build cache above DOCKER_BUILD_CACHE_CAP (host + dind).
    # Does NOT remove: named volumes (model weights, OW data), images in use.
    set -a; source "$ENV_FILE" 2>/dev/null || true; set +a
    echo "[portal-5] Pruning unused Docker resources..."
    docker system prune -f
    _disk_hygiene
    echo ""
    echo "[portal-5] Current Docker disk usage:"
    docker system df
    ;;
  down)
    _do_down
    ;;

  backup)
    _launch_backup "$@"
    ;;

  restore)
    _launch_restore "$@"
    ;;

  build-lab-attack)
    _launch_build_lab_attack
    ;;

  build-binresearch)
    _launch_build_binresearch
    ;;

  rebuild)
    # Rebuild and restart all Docker images (pipeline + MCP servers)
    _sync_venv_when_lock_ahead
    set -a; source "$ENV_FILE" 2>/dev/null || true; set +a
    _setup_compose_logging_override
    cd "$COMPOSE_DIR"
    BUILD_SERVICES="$(_compose_built_services)"
    [ -n "$BUILD_SERVICES" ] || { echo "[portal-5] could not derive the services to build from compose" >&2; exit 1; }
    echo "[portal-5] Rebuilding: $BUILD_SERVICES"
    # shellcheck disable=SC2086
    _build_images_serially $BUILD_SERVICES || exit 1
    echo "[portal-5] Building native arm64 PowerShell + data sandbox images and loading into DinD..."
    _ensure_sandbox_images --rebuild
    echo "[portal-5] Restarting rebuilt containers for enabled modules..."
    _disabled_compose="$(_portal_module_services --disabled --kind compose)"
    _keep=""
    for svc in $BUILD_SERVICES; do
        if printf '%s\n' "$_disabled_compose" | grep -qx -- "$svc"; then
            echo "[portal-5]   not restarting ${svc} (module disabled)"
            continue
        fi
        _keep="$_keep $svc"
    done
    # shellcheck disable=SC2086
    docker compose up -d --no-deps $_keep
    _portal_module_services --apply --kind compose --stop-only
    _portal_module_services --apply --kind host
    echo "[portal-5] Restarting enabled native MCP services..."
    _restart_native_mcps
    # A rebuild and the Jarvis snapshot pin are one step: queued jobs must run the code the
    # stack was just built from (10-30: a rebuild without a re-pin failed every canary).
    echo "[portal-5] Re-pinning queued job snapshots to HEAD..."
    (cd "$PORTAL_ROOT" && uv run portal arm snapshot-pin) \
        || echo "[portal-5] WARNING: snapshot re-pin refused — Jarvis jobs would run stale code" >&2
    (cd "$PORTAL_ROOT" && uv run portal arm archive-canaries) \
        || echo "[portal-5] WARNING: canary archive refused — a running job still owns the baselines" >&2
    # Disk hygiene: prune superseded/dangling images + build cache (host and
    # dind), return freed space to the host, report the savings — only after
    # the rebuilt stack is up.
    _disk_hygiene
    echo "[portal-5] Done. Check status: ./launch.sh status"
    ;;

  rebuild-mcp)
    # Rebuild and restart all MCP containers (e.g. after a docker-compose.yml or Dockerfile.mcp change)
    set -a; source "$ENV_FILE" 2>/dev/null || true; set +a
    _setup_compose_logging_override
    cd "$COMPOSE_DIR"
    MCP_SERVICES="$(_compose_built_services --mcp)"
    echo "[portal-5] Rebuilding MCP images..."
    # shellcheck disable=SC2086
    _build_images_serially $MCP_SERVICES || exit 1
    echo "[portal-5] Building native arm64 PowerShell + data sandbox images and loading into DinD..."
    _ensure_sandbox_images --rebuild
    echo "[portal-5] Restarting MCP containers..."
    docker compose up -d --no-deps $MCP_SERVICES
    echo "[portal-5] Done. Check status: ./launch.sh status"
    ;;

  restart-mcp)
    # Recreate/restart all MCP containers and native MCPs without rebuilding (applies .env changes)
    set -a; source "$ENV_FILE" 2>/dev/null || true; set +a
    _setup_compose_logging_override
    cd "$COMPOSE_DIR"
    MCP_SERVICES="$(_compose_built_services --mcp)"
    echo "[portal-5] Restarting MCP containers..."
    docker compose up -d --no-deps --force-recreate $MCP_SERVICES
    _restart_native_mcps
    echo "[portal-5] Done. Check status: ./launch.sh status"
    ;;

  update)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli update "${@:2}"
    ;;

  clean)
    cd "$COMPOSE_DIR"
    echo "[portal-5] Stopping services..."
    docker compose --profile telegram --profile slack down

    echo "[portal-5] Removing Open WebUI data volume..."
    # Remove only the open-webui-data volume — NOT ollama-models
    # Docker Compose prefixes volumes with the project directory name
    project_name=$(basename "$COMPOSE_DIR")
    docker volume rm "${project_name}_open-webui-data" 2>/dev/null \
        || docker volume rm "open-webui-data" 2>/dev/null \
        || echo "  Note: volume may not exist yet (first clean)"

    echo "[portal-5] Clean complete."
    echo "  Ollama models preserved (use clean-all to wipe everything)."
    echo "  Run ./launch.sh up for a fresh Open WebUI."
    ;;
  clean-all)
    cd "$COMPOSE_DIR"
    docker compose --profile telegram --profile slack down -v --remove-orphans 2>/dev/null || true
    docker volume rm portal-5_ollama-models 2>/dev/null || true
    echo "[portal-5] Full clean complete (all volumes removed including Ollama models)."
    echo "WARNING: Models will re-download on next up (several GB)."
    ;;
  seed)
    cd "$COMPOSE_DIR"
    echo "[portal-5] Seeding Open WebUI (updates Portal presets in place)..."
    docker compose run --rm openwebui-init
    echo "[portal-5] Seed complete. To delete and recreate every preset: ./launch.sh reseed"
    ;;
  reseed)
    cd "$COMPOSE_DIR"
    echo "[portal-5] Force-reseeding Open WebUI (deletes and recreates all presets)..."
    echo "[portal-5] This updates persona prompts, workspace toolIds, and all model presets."
    FORCE_RESEED=true docker compose run --rm -e FORCE_RESEED=true openwebui-init
    echo "[portal-5] Reseed complete."
    ;;
  logs)
    cd "$COMPOSE_DIR"
    docker compose logs -f "${2:-portal-pipeline}"
    ;;
  status)
    set -a; source "$ENV_FILE" 2>/dev/null || true; set +a
    _cmd_status
    ;;

  pull-models)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli models pull "${@:2}"
    ;;

  refresh-models)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli models refresh "${@:2}"
    ;;

  add-user)
    _launch_add_user "$@"
    ;;

  list-users)
    _launch_list_users
    ;;

  install-ollama)
    _launch_install_ollama
    ;;

  install-omlx)
    _launch_install_omlx
    ;;

  install-music)
    shift
    _launch_install_music "$@"
    ;;

  install-diagram)
    shift
    _launch_install_diagram "$@"
    ;;

  install-netforensics)
    command -v brew >/dev/null 2>&1 || { echo "[portal-5] ERROR: Homebrew is required: https://brew.sh"; exit 1; }
    # The formula is the command-line build: it ships tshark, no GUI and no capture helper.
    command -v tshark >/dev/null 2>&1 || brew install wireshark || exit 1
    echo "[portal-5] $(tshark --version 2>/dev/null | head -1) ready for the netforensics MCP (port 8941)"
    ;;

  install-mflux)
    shift
    _launch_install_mflux "$@"
    ;;

  start-mflux)
    _launch_start_mflux
    ;;

  stop-mflux)
    _launch_stop_mflux
    ;;

  pull-mflux-models)
    _launch_pull_mflux_models
    ;;

  install-video-mlx)
    shift
    _launch_install_video_mlx "$@"
    ;;

  start-video-mlx)
    _launch_start_video_mlx
    ;;

  stop-video-mlx)
    _launch_stop_video_mlx
    ;;

  pull-video-mlx-models)
    shift
    _launch_pull_video_mlx_models "$@"
    ;;

  pull-asr-models)
    shift
    _launch_pull_asr_models "$@"
    ;;

  start-speech)
    _launch_start_speech
    ;;

  install-powermetrics)
    _launch_install_powermetrics
    ;;

  uninstall-powermetrics)
    _launch_uninstall_powermetrics
    ;;

  install-arm-queue)
    _launch_install_arm_queue
    ;;

  uninstall-arm-queue)
    _launch_uninstall_arm_queue
    ;;

  stop-speech)
    _launch_stop_speech
    ;;

  workspace-init)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli workspace init "${@:2}"
    ;;

  workspace-status)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli workspace status "${@:2}"
    ;;

  workspace-clean)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli workspace clean "${@:2}"
    ;;

  workspace-show)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli workspace show "${@:2}"
    ;;

  start-transcribe)
    _launch_start_transcribe
    ;;

  stop-transcribe)
    _launch_stop_transcribe
    ;;

  apply-model-params)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli models apply-params "${@:2}"
    ;;

  import-gguf)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli models import-gguf "${@:2}"
    ;;

  apply-mtp-drafts)
    exec "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli models apply-mtp-drafts "${@:2}"
    ;;

  sync-config)
    "$PORTAL_ROOT/.venv/bin/python" -m portal.platform.inference.cli sync-config "${@:2}" || exit $?
    # `seed` skips presets that already exist, so a changed workspace prompt or tool binding
    # never reaches Open WebUI's live presets until `reseed`: say so instead of staying silent.
    "$PORTAL_ROOT/.venv/bin/python" "$PORTAL_ROOT/scripts/check_owui_preset_drift.py" \
      || echo "[portal-5] ⚠️  Open WebUI presets are stale vs imports/openwebui/workspaces: run ./launch.sh reseed"
    # Direct-to-oMLX clients (IDE paths) get the seat's sampling as oMLX's
    # per-model defaults; the pipeline already sends it explicitly.
    if [ -d "$HOME/.omlx" ]; then
      "$PORTAL_ROOT/.venv/bin/python" "$PORTAL_ROOT/scripts/omlx_seat_defaults.py" \
        || echo "[portal-5] ⚠️  oMLX seat defaults sync failed (pipeline traffic unaffected)"
      # Gemma 4 conversions: anchor a no-think turn after a tool response.
      "$PORTAL_ROOT/.venv/bin/python" "$PORTAL_ROOT/scripts/omlx_chat_template_patch.py" \
        || echo "[portal-5] ⚠️  oMLX chat-template patch failed (see scripts/omlx_chat_template_patch.py)"
    fi
    ;;


    # `help` (also -h, --help) prints this list and exits without touching the
    # stack, so a lane worktree has a safe way to discover the commands. An
    # unknown command prints the same list but exits non-zero (2026-12-04).
    help|-h|--help|*)
    if [ "${1:-up}" != "help" ] && [ "${1:-up}" != "-h" ] && [ "${1:-up}" != "--help" ]; then
        echo "[portal-5] Unknown command: '$1' (command list below; run './launch.sh help' any time)" >&2
        _portal_unknown_cmd=1
    fi
    echo "Usage: ./launch.sh [help|up|down|rebuild|rebuild-mcp|restart-mcp|clean|clean-all|prune|seed|reseed|logs|status|sync-config|update|pull-models|refresh-models|import-gguf|test|route-sweep|promptfoo|add-user|list-users|backup|restore|up-telegram|up-slack|up-channels|install-ollama|install-omlx|install-music|install-diagram|install-netforensics|install-mflux|start-mflux|stop-mflux|pull-mflux-models|install-video-mlx|start-video-mlx|stop-video-mlx|pull-video-mlx-models|pull-asr-models|start-speech|stop-speech|start-transcribe|stop-transcribe|install-powermetrics|uninstall-powermetrics|rebuild|workspace-init|workspace-status|workspace-clean|workspace-show|apply-mtp-drafts|build-lab-attack|build-binresearch]"
    echo ""
    echo "  help                  Show this command list (touches nothing; safe from a worktree)"
    echo "  up                    Start all services (first run auto-generates secrets)"
    echo "  install-ollama        Install Ollama natively via brew (Apple Silicon recommended)"
    echo "  install-omlx          Re-render + reload the oMLX LaunchAgent (fixed venv, :8085)"
    echo "  install-music         Install music MCP (ACE-Step 1.5 XL-Turbo, port 8912)"
    echo "  install-diagram       Install the Mermaid renderer for the diagram MCP (port 8951, host-native)"
    echo "  install-netforensics  Install tshark for PCAP analysis (netforensics MCP, port 8941)"
    echo "  install-mflux         Install MFLUX MCP — MLX-native image generation (Apple Silicon), port 8933"
    echo "  start-mflux           Start (or install) the MFLUX MCP launchd service"
    echo "  stop-mflux            Stop the MFLUX MCP launchd service"
    echo "  pull-mflux-models     Pre-pull MFLUX weights (flux2-klein-4b + flux3-image-klein + qwen-image-2.1-turbo + z-image-turbo)"
    echo "  install-video-mlx     Install Video-MLX MCP — LTX-2.5 MLX video generation (Apple Silicon), port 8935"
    echo "  start-video-mlx       Start (or install) the Video-MLX MCP launchd service"
    echo "  stop-video-mlx        Stop the Video-MLX MCP launchd service"
    echo "  pull-video-mlx-models Pre-pull LTX-2.5 model packs (q4 default; pass repo ids for others)"
    echo "  pull-asr-models       Fetch MLX ASR weights (:8924 Parakeet + Sortformer, :8918 Qwen3-ASR)"
    echo "  start-speech          Start MLX Speech server (Kokoro + Chatterbox clone + Qwen3-ASR)"
    echo "  stop-speech           Stop MLX Speech server"
    echo "  start-transcribe      Start MLX Transcribe server (Parakeet transcript + Sortformer diarization, :8924)"
    echo "  stop-transcribe       Stop MLX Transcribe server"
    echo "  install-arm-queue     Install the unattended arm queue runner (launchd KeepAlive agent)"
    echo "  uninstall-arm-queue   Stop the arm queue runner for maintenance (jobs resume on restart)"
    echo ""
    echo "  workspace-init        Create shared workspace directory structure (uploads, generated/*)"
    echo "  workspace-status      Show file counts and disk usage per category"
    echo "  workspace-clean       Dry-run (default) or --apply per-category retention over generated/*"
    echo "  workspace-show        Print resolved paths for the current configuration"
    echo "  install-powermetrics        Install powermetrics daemon (sudo) — power telemetry for cost tracking"
    echo "  uninstall-powermetrics      Remove powermetrics daemon (sudo)"
    echo "  install-arm-queue     Install the unattended arm queue runner (launchd KeepAlive agent)"
    echo "  uninstall-arm-queue   Stop the arm queue runner for maintenance (jobs resume on restart)"
    echo "  rebuild               Rebuild all Docker images (pipeline + MCP) + restart (after git pull)"
    echo "  build-lab-attack      Build the arm64 attack image (portal5-attack) for the lab-exec lane + load into DinD"
    echo "  build-binresearch     Build the arm64 RE toolchain image (portal5-binresearch) for the harness + load into DinD"
    echo "  update                Full update: git pull, Docker images, rebuilds, re-seed (no model downloads)"
    echo "                          --refresh-models Also refresh Ollama models (off by default; disk is finite)"
    echo "                          --models-only   Only refresh models (Ollama)"
    echo "                          --yes / -y      Skip confirmation prompts"
      echo "  up-telegram           Force-start Telegram bot (auto-detected by 'up' when TELEGRAM_BOT_TOKEN is set)"
    echo "  up-slack              Force-start Slack bot (auto-detected by 'up' when SLACK_BOT_TOKEN + SLACK_APP_TOKEN are set)"
    echo "  up-channels           Force-start both Telegram and Slack bots"
    echo "  lab-up                Start Incalmo C2 (lab profile)"
    echo "  lab-down              Stop all lab services"
    echo "  lab-status            Show lab container status"
    echo "  test                  Run end-to-end smoke tests against the live stack"
    echo "  route-sweep           One real turn per production workspace through the live Pipeline"
    echo "  promptfoo [area]      Run LLM quality evals (coding|daily|reasoning|security|document|media|strategic|all)"
    echo "  down                  Stop all services (data preserved)"
    echo "  prune                 Reclaim disk: stopped containers, dangling + superseded Portal"
    echo "                          images, build cache over DOCKER_BUILD_CACHE_CAP (never volumes)"
    echo "  clean                 Stop + wipe Open WebUI data (Ollama models preserved)"
    echo "  clean-all             Stop + wipe everything including Ollama models"
    echo "  sync-config           Regenerate derived artifacts from config/portal.yaml"
    echo "                          (workspace_routing in backends.yaml, .mcp.json, OWUI presets)"
    echo "  seed                  Re-run Open WebUI seeding (workspaces + personas + tools)"
    echo "  logs [svc]            Tail logs (default: portal-pipeline; also: open-webui, searxng)"
    echo "  status                Show service status and health"
    echo "  pull-models           Pull all Portal 5 Ollama models (30-90 min)"
    echo "  refresh-models        Check all models for updates (skips unchanged models)"
    echo "  apply-model-params        Create Ollama ctx-tagged variants (e.g. qwen3-coder:480b-...-ctx32k)"
    echo "  apply-mtp-drafts          Wire Qwen3.6-27B MTP A/B pair (q8_0 base + mtp-q4 draft → portal5/... tag)"
    echo "  import-gguf <path> [name]  Import a locally downloaded GGUF file into Ollama"
    echo "  add-user <email> [name] [role]  Create a user account"
    echo "  list-users            List all registered users"
    echo "  backup                Back up all data to ./backups/ (or specified path)"
    echo "  restore               Restore data from a backup directory"
    exit "${_portal_unknown_cmd:-0}"
    ;;
esac
