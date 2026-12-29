#!/usr/bin/env bash
# util.sh — Portal 5 utility functions (sourced by launch.sh)
# shellcheck shell=bash

# ── JSON parsing helper ────────────────────────────────────────────────────────
# Prefer jq (faster), fall back to python3 if unavailable.
if command -v jq &>/dev/null; then
    _USE_JQ=true
else
    _USE_JQ=false
fi

OLLAMA_MIN_VERSION="0.32.4"

_version_at_least() {
    local have="$1" need="$2"
    local have_major have_minor have_patch need_major need_minor need_patch
    IFS=. read -r have_major have_minor have_patch <<< "$have"
    IFS=. read -r need_major need_minor need_patch <<< "$need"
    have_major=${have_major:-0}; have_minor=${have_minor:-0}; have_patch=${have_patch:-0}
    need_major=${need_major:-0}; need_minor=${need_minor:-0}; need_patch=${need_patch:-0}
    [ "$have_major" -gt "$need_major" ] ||
        { [ "$have_major" -eq "$need_major" ] && [ "$have_minor" -gt "$need_minor" ]; } ||
        { [ "$have_major" -eq "$need_major" ] && [ "$have_minor" -eq "$need_minor" ] &&
          [ "$have_patch" -ge "$need_patch" ]; }
}

# Usage: _jq_get <json_string> <jq_filter> <python_fallback_expr> [default]
# Example: _jq_get "$JSON" '.status // "?"' "d.get('status','?')"
_json_get() {
    local json="$1" jq_filter="$2" py_expr="$3" default="${4:-}"
    if $_USE_JQ; then
        echo "$json" | jq -r "$jq_filter" 2>/dev/null || echo "${default}"
    else
        echo "$json" | python3 -c "import json,sys; d=json.load(sys.stdin); print($py_expr)" 2>/dev/null || echo "${default}"
    fi
}

# ── Worktree guard ────────────────────────────────────────────────────────────
# A lane worktree shares the live compose project name, so a stack command run
# there stops or recreates the LIVE containers (2026-10-20 seed, 2026-11-20 up).

# Returns 0 when ROOT is a git worktree other than the live checkout.
_portal_is_lane_worktree() {
    local root="${1:-$PORTAL_ROOT}" live gitdir common toplevel
    git -C "$root" rev-parse --git-dir >/dev/null 2>&1 || return 1
    gitdir="$(cd "$root" && cd "$(git -C "$root" rev-parse --absolute-git-dir)" && pwd -P)" || return 1
    common="$(cd "$root" && cd "$(git -C "$root" rev-parse --git-common-dir)" && pwd -P)" || return 1
    [ "$common" = "$gitdir" ] || return 0
    live="${PORTAL_LIVE_CHECKOUT:-$HOME/projects/portal-5}"
    [ -d "$live" ] || return 1
    toplevel="$(cd "$root" && cd "$(git -C "$root" rev-parse --show-toplevel)" && pwd -P)" || return 1
    [ "$toplevel" != "$(cd "$live" && pwd -P)" ]
}

# Refuses CMD from a lane worktree; returns 0 when the caller may proceed.
_portal_refuse_lane_worktree() {
    local cmd="${1:-up}" root="${2:-$PORTAL_ROOT}" live
    if [ "${PORTAL_ALLOW_STACK_FROM_WORKTREE:-}" = "1" ]; then
        return 0
    fi
    _portal_is_lane_worktree "$root" || return 0
    live="${PORTAL_LIVE_CHECKOUT:-$HOME/projects/portal-5}"
    cat >&2 <<EOF
[portal-5] REFUSED: '$cmd' from a lane worktree ($root).

This worktree shares the live Docker Compose project name, so a stack command
here stops or recreates the LIVE Portal 5 containers (2026-11-20: a lane's bare
'./launch.sh' ran 'up' and destroyed the stack).

Run stack commands from the live checkout: $live
Lanes may run './launch.sh help' to list commands (it touches nothing).
Override, orchestrator only: PORTAL_ALLOW_STACK_FROM_WORKTREE=1
EOF
    exit 1
}

# ── Secret generation ─────────────────────────────────────────────────────────
generate_secret() {
    # Works on macOS (LibreSSL) and Linux (OpenSSL)
    openssl rand -base64 32 | tr -d '/+=' | head -c 43
}

# ── Hardware check ──────────────────────────────────────────────────────────
_check_hardware() {
    echo "[portal-5] Checking system requirements..."
    WARN=0

    # RAM check (need ≥16GB, warn below 32GB for full model catalog)
    # Cross-platform: /proc/meminfo on Linux, sysctl on macOS
    RAM_GB=0
    if [ "$(uname -s)" = "Darwin" ]; then
        # macOS
        MEM_BYTES=$(sysctl -n hw.memsize 2>/dev/null || echo 0)
        RAM_GB=$(( MEM_BYTES / 1024 / 1024 / 1024 ))
    elif [ -f /proc/meminfo ]; then
        # Linux
        MEM_KB=$(awk '/MemTotal/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)
        RAM_GB=$(( MEM_KB / 1024 / 1024 ))
    fi

    if [ "$RAM_GB" -lt 16 ] 2>/dev/null; then
        echo "  ⚠️  RAM: ${RAM_GB}GB detected — 16GB minimum required"
        echo "     Portal 5 may crash or fail to load models"
        WARN=1
    elif [ "$RAM_GB" -lt 32 ] 2>/dev/null; then
        echo "  ℹ️  RAM: ${RAM_GB}GB — enough for core models (32GB+ for full catalog)"
    elif [ "$RAM_GB" -gt 0 ]; then
        echo "  ✅ RAM: ${RAM_GB}GB"
    fi

    # Disk check (need ≥20GB free; FLUX alone is ~12GB)
    # Check root filesystem "/" - more reliable than current directory on macOS
    DISK_FREE=$(python3 -c "import shutil; print(shutil.disk_usage('/').free // 1024**3)" 2>/dev/null || \
                df -k / 2>/dev/null | tail -1 | awk '{printf "%d\n", $4/1024/1024}' || \
                echo 0)
    if [ "$DISK_FREE" -lt 20 ] 2>/dev/null; then
        echo "  ⚠️  Disk: ${DISK_FREE}GB free — 20GB minimum (FLUX model is 12GB)"
        echo "     Free up disk space before continuing: docker system prune -a"
        WARN=1
    elif [ "$DISK_FREE" -lt 50 ] 2>/dev/null; then
        echo "  ℹ️  Disk: ${DISK_FREE}GB free — enough for core stack (50GB+ for all models)"
    else
        echo "  ✅ Disk: ${DISK_FREE}GB free"
    fi

    # Docker check (with timeout — Docker Desktop can hang in zombie state)
    local _docker_ok=0
    if command -v timeout &>/dev/null; then
        timeout 5 docker info &>/dev/null && _docker_ok=1
    else
        # macOS has no `timeout` — use bash background process with kill
        ( docker info &>/dev/null ) & local _dpid=$!
        ( sleep 5 && kill -9 $_dpid &>/dev/null ) & local _kpid=$!
        wait $_dpid 2>/dev/null && _docker_ok=1
        kill -9 $_kpid 2>/dev/null; wait $_kpid 2>/dev/null || true
    fi
    if [ "$_docker_ok" -eq 1 ]; then
        echo "  ✅ Docker: running"
    else
        # Check if Docker process exists but is unresponsive (zombie/hung state)
        if pgrep -f "com.docker.backend|Docker.app" &>/dev/null; then
            echo "  ❌ Docker: process running but unresponsive (hung daemon)"
            echo ""
            echo "  This happens when Docker Desktop enters a zombie state."
            echo "  Fix: kill Docker and restart from /Applications"
            echo ""
            printf "  Kill hung Docker processes now? [y/N] "
            read -r confirm
            if [ "$confirm" = "y" ] || [ "$confirm" = "Y" ]; then
                echo "  Killing Docker processes..."
                pkill -f "com.docker.backend" 2>/dev/null || true
                pkill -f "com.docker.driver.amd" 2>/dev/null || true
                pkill -f "com.docker.qemu" 2>/dev/null || true
                pkill -f "com.docker.hyperkit" 2>/dev/null || true
                pkill -f "com.docker.vmnetd" 2>/dev/null || true
                pkill -f "Docker.app" 2>/dev/null || true
                echo "  ✅ Docker processes killed."
                echo ""
                echo "  Now open Docker Desktop from /Applications and wait for it to start."
                echo "  Then run: ./launch.sh up"
                exit 1
            else
                echo "  Aborted. Restart Docker Desktop manually and retry."
                exit 1
            fi
        else
            echo "  ❌ Docker: not running — start Docker Desktop and retry"
            exit 1
        fi
    fi

    # Apple Silicon detection (helpful context)
    ARCH=$(uname -m)
    if [ "$ARCH" = "arm64" ]; then
        echo "  ✅ Platform: Apple Silicon — Metal acceleration available"
        # Version/liveness are read from the live API, not a PATH-resolved
        # `ollama` binary — `command -v ollama` can silently resolve to a
        # stale/wrong install (e.g. Homebrew's, disabled 2026-08-10 for
        # shipping below OLLAMA_MIN_VERSION) while the correct server
        # (com.portal5.ollama LaunchDaemon) is what's actually serving :11434.
        OLLAMA_API_VER=$(curl -s http://localhost:11434/api/version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
        if [ -n "$OLLAMA_API_VER" ]; then
            if _version_at_least "$OLLAMA_API_VER" "$OLLAMA_MIN_VERSION"; then
                echo "  ✅ Ollama: native ($OLLAMA_API_VER) — Metal GPU active"
            else
                echo "  ⚠️  Ollama ${OLLAMA_API_VER} is below required ${OLLAMA_MIN_VERSION}"
                echo "     Upgrade the active server before launch; older MLX builds can evict pinned models"
                WARN=1
            fi
        else
            echo "  ⚠️  Ollama not responding on :11434 — restart it:"
            echo "     $(_portal5_root launchctl-system com.portal5.ollama 'sudo launchctl kickstart -k system/com.portal5.ollama')"
            WARN=1
        fi
        # Image/video generation is host-native MLX now (mflux :8933, video-mlx
        # :8935), managed by their own launchd services — see ./launch.sh
        # install-mflux / install-video-mlx. Not checked here.
    elif [ "$ARCH" = "x86_64" ]; then
        # Check for NVIDIA GPU
        if command -v nvidia-smi &>/dev/null && nvidia-smi -L &>/dev/null 2>&1; then
            GPU=$(nvidia-smi -L 2>/dev/null | head -1 | sed 's/GPU 0: //' | cut -d'(' -f1)
            echo "  ✅ GPU: $GPU (CUDA acceleration available)"
        else
            echo "  ℹ️  GPU: No NVIDIA GPU detected — CPU inference (slower)"
        fi
    fi

    if [ "$WARN" -eq 1 ]; then
        echo ""
        echo "[portal-5] ⚠️  System requirements warning — see above"
        if [ -t 0 ]; then
            echo "           Press Enter to continue anyway, or Ctrl+C to abort"
            read -r _
        else
            echo "           No terminal attached — continuing automatically."
        fi
    fi
}

# ── Durable host-native MCP supervision ──────────────────────────────────────
_ensure_native_mcp_service() {
    local service="$1" label="$2" port="$3" log_name="$4"
    local wrapper="$PORTAL_ROOT/scripts/native-mcp-service.sh"
    local log_dir="$HOME/.portal5/logs"
    local pid_file="/tmp/portal-${service}.pid"

    if curl -fsS "http://localhost:${port}/health" &>/dev/null 2>&1; then
        echo "[portal-5]   ✅ ${service}: running on :${port}"
        return 0
    fi

    mkdir -p "$log_dir"
    chmod +x "$wrapper"

    if [ "$(uname -s)" = "Darwin" ]; then
        local agent_dir="$HOME/Library/LaunchAgents"
        local plist="$agent_dir/${label}.plist"
        local domain="gui/$(id -u)"
        mkdir -p "$agent_dir"

        cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${label}</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>${wrapper}</string>
        <string>${service}</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PORTAL_ROOT</key>
        <string>${PORTAL_ROOT}</string>
    </dict>
    <key>WorkingDirectory</key>
    <string>${PORTAL_ROOT}</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>ThrottleInterval</key>
    <integer>10</integer>
    <key>StandardOutPath</key>
    <string>${log_dir}/${log_name}.log</string>
    <key>StandardErrorPath</key>
    <string>${log_dir}/${log_name}.log</string>
</dict>
</plist>
PLIST

        launchctl bootout "${domain}/${label}" 2>/dev/null || true
        if launchctl bootstrap "$domain" "$plist"; then
            rm -f "$pid_file"
            echo "[portal-5]   ✅ ${service}: launchd supervision enabled on :${port}"
        else
            echo "[portal-5]   ⚠️  ${service}: launchd registration failed; see ${log_dir}/${log_name}.log"
            return 1
        fi
    else
        nohup "$wrapper" "$service" >> "$log_dir/${log_name}.log" 2>&1 &
        echo $! > "$pid_file"
        echo "[portal-5]   ✅ ${service}: started on :${port} (PID $!)"
    fi
}

# ── Install bounded host-log rotation agent ────────────────────────────────
_install_log_rotation_agent() {
    local ARCH _lr_label _lr_src _lr_dst _lr_domain
    ARCH=$(uname -m)
    _lr_label="com.portal5.log-rotate"
    _lr_src="$PORTAL_ROOT/deploy/launchd/${_lr_label}.plist"
    _lr_dst="$HOME/Library/LaunchAgents/${_lr_label}.plist"
    _lr_domain="gui/$(id -u)"
    if [ -f "$_lr_src" ] && [ "$(uname -s)" = "Darwin" ] && [ "$ARCH" = "arm64" ]; then
        mkdir -p "$HOME/.portal5/logs" "$HOME/Library/LaunchAgents"
        sed -e "s#__PORTAL_ROOT__#${PORTAL_ROOT}#g" \
            -e "s#__LOG_DIR__#${HOME}/.portal5/logs#g" \
            "$_lr_src" > "$_lr_dst"
        if ! launchctl print "${_lr_domain}/${_lr_label}" &>/dev/null 2>&1; then
            launchctl bootstrap "$_lr_domain" "$_lr_dst" &>/dev/null \
                && echo "[portal-5]   ✅ host log rotation: hourly launchd job enabled" \
                || echo "[portal-5]   ⚠️  host log rotation: launchd registration failed"
        fi
    fi
}


# ── Module service reconcile (map lives in config, not here) ────────────────
_portal_module_services() {
    local py="$PORTAL_ROOT/.venv/bin/python"
    if [ ! -x "$py" ]; then
        echo "[portal-5]   ❌ project interpreter missing: $py" >&2
        return 1
    fi
    PYTHONPATH="$PORTAL_ROOT${PYTHONPATH:+:$PYTHONPATH}" \
        "$py" -m portal.platform.inference.cli module services "$@"
}

# Kickstart every enabled native MCP from config, even if /health is already up.
_restart_native_mcps() {
    local uid label port tries n healthy roster failed
    uid="$(id -u)"
    failed=0
    if [ "$(uname -s)" != "Darwin" ]; then
        echo "[portal-5]   native MCP restart skipped (not macOS)"
        return 0
    fi
    tries="${PORTAL_NATIVE_MCP_HEALTH_TRIES:-60}"
    roster="$(_portal_module_services --native-mcp)" || {
        echo "[portal-5]   native MCP roster unavailable"
        return 1
    }
    if [ -z "$roster" ]; then
        echo "[portal-5]   no enabled native MCP services"
        return 0
    fi
    while read -r label port; do
        [ -n "$label" ] || continue
        if ! launchctl kickstart -k "gui/${uid}/${label}"; then
            echo "[portal-5]   ${label}: kickstart failed"
            failed=1
            continue
        fi
        if [ -z "${port:-}" ]; then
            echo "[portal-5]   ${label}: kickstarted, no health port"
            continue
        fi
        healthy=0
        n=0
        while [ "$n" -lt "$tries" ]; do
            if curl -fsS --max-time 2 "http://127.0.0.1:${port}/health" >/dev/null 2>&1; then
                healthy=1
                break
            fi
            n=$((n + 1))
            if [ "$n" -lt "$tries" ]; then
                sleep 1
            fi
        done
        if [ "$healthy" -eq 1 ]; then
            echo "[portal-5]   ${label}: healthy :${port}"
        else
            echo "[portal-5]   ${label}: health timeout :${port}"
            failed=1
        fi
    done <<< "$roster"
    [ "$failed" -eq 0 ]
}

# ── The load guard's oMLX memory numbers ─────────────────────────────────────
# An oMLX cold load is admitted only inside the engine's own prefill-safe share of
# its ceiling (past it oMLX aborts mid-prefill, which no fallback can recover). Read
# that share, and the memory-guard tier whose reclaim share decides how much of an
# Ollama resident comes off that ceiling, from the engine's settings, so the guard
# uses the engine's numbers rather than a copy of them. Exported before
# `docker compose up`; empty = the guard's previous behaviour.
export_omlx_memory_settings() {
    local settings="${OMLX_SERVER_SETTINGS:-$HOME/.omlx/settings.json}"
    [ -f "$settings" ] || return 0
    local zone tier output
    output="$(python3 - "$settings" <<'PY'
import json, sys
try:
    memory = json.load(open(sys.argv[1])).get("memory") or {}
except Exception:
    sys.exit(0)
zone = float(memory.get("prefill_safe_zone_ratio") or 0)
print(zone if 0 < zone <= 1 else "-", memory.get("memory_guard_tier") or "-")
PY
)" || return 0
    read -r zone tier <<< "$output" || true
    if [ -z "${OMLX_PREFILL_SAFE_ZONE_RATIO:-}" ] && [ -n "${zone:-}" ] && [ "$zone" != "-" ]; then
        export OMLX_PREFILL_SAFE_ZONE_RATIO="$zone"
        echo "[portal-5] Load guard: oMLX prefill-safe zone ${zone} of its ceiling (from ${settings})"
    fi
    if [ -z "${OMLX_MEMORY_GUARD_TIER:-}" ] && [ -n "${tier:-}" ] && [ "$tier" != "-" ]; then
        export OMLX_MEMORY_GUARD_TIER="$tier"
    fi
}

# Mount the lab SSH files only when they exist: Docker creates a directory at a
# missing bind source. Unset, compose mounts /dev/null and the container log says
# the Proxmox lab shell tools are off.
export_proxmox_secret_mounts() {
    local key="${PROXMOX_SSH_KEY:-}"
    [ -n "$key" ] || key="$(grep -E '^PROXMOX_SSH_KEY=' "${ENV_FILE:-.env}" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d "\"'" || true)"
    [ -n "$key" ] || key="$HOME/.ssh/portal-lab_id_ed25519"
    key="${key/#\~/$HOME}"
    if [ -f "$key" ]; then export PROXMOX_SSH_KEY_MOUNT="$key"; fi
    if [ -f "$HOME/.ssh/known_hosts" ]; then export PROXMOX_KNOWN_HOSTS_MOUNT="$HOME/.ssh/known_hosts"; fi
}

# ── `up` health gate: wait for every enabled service to answer /health ──────
# Roster is derived from config/portal.yaml (mcp_fleet + host_jobs) via
# `_portal_module_services --health-roster`; never hardcoded here. Waits up to
# PORTAL_UP_HEALTH_TRIES seconds, then prints a per-service table and exits
# non-zero naming the ones that never answered.
_wait_up_health() {
    local roster tries ident port kind
    tries="${PORTAL_UP_HEALTH_TRIES:-90}"
    roster="$(_portal_module_services --health-roster)" || {
        echo "[portal-5]   health roster unavailable"
        return 1
    }
    if [ -z "$roster" ]; then
        echo "[portal-5]   no enabled services to gate"
        return 0
    fi

    local -a _ids=() _ports=() _kinds=()
    while IFS=' ' read -r ident port kind; do
        [ -n "${ident:-}" ] || continue
        [ -n "${port:-}" ] || continue
        _ids+=("$ident")
        _ports+=("$port")
        _kinds+=("${kind:-}")
    done <<< "$roster"

    local _n=${#_ids[@]}
    [ "$_n" -gt 0 ] || return 0

    echo "[portal-5] Waiting for $_n enabled services to answer /health (timeout ${tries}s)..."
    local _remaining _i
    while [ "$tries" -gt 0 ]; do
        _remaining=0
        for ((_i = 0; _i < _n; _i++)); do
            [ -n "${_ids[$_i]:-}" ] || continue
            if curl -fsS --max-time 2 "http://127.0.0.1:${_ports[$_i]}/health" >/dev/null 2>&1; then
                echo "[portal-5]   ✅ ${_ids[$_i]}: healthy :${_ports[$_i]}"
                _ids[$_i]=""
                continue
            fi
            _remaining=$((_remaining + 1))
        done
        [ "$_remaining" -eq 0 ] && { echo "[portal-5]   all services healthy."; return 0; }
        tries=$((tries - 1))
        [ "$tries" -gt 0 ] && sleep 1
    done

    echo ""
    echo "[portal-5] ❌ Not all services answered /health within the timeout:"
    echo ""
    printf "  %-34s %-6s %-8s %s\n" "SERVICE" "KIND" "PORT" "STATE"
    printf "  %-34s %-6s %-8s %s\n" "-------" "----" "----" "-----"
    for ((_i = 0; _i < _n; _i++)); do
        [ -n "${_ids[$_i]:-}" ] || continue
        printf "  %-34s %-6s %-8s %s\n" "${_ids[$_i]}" "${_kinds[$_i]:-}" ":${_ports[$_i]}" "not answering"
    done
    echo ""
    echo "[portal-5]   host logs:  ls ~/.portal5/logs/"
    echo "[portal-5]   containers: docker compose -f deploy/portal-5/docker-compose.yml logs <service>"
    return 1
}

# Start every compose service except those belonging to a disabled module.
# $1 is the profile flag string (`--profile telegram`), possibly empty.
_compose_up_enabled() {
    local profiles="$1"
    local disabled svc
    local -a start=()
    disabled="$(_portal_module_services --disabled --kind compose)"
    # shellcheck disable=SC2086
    while IFS= read -r svc; do
        [ -n "$svc" ] || continue
        if printf '%s\n' "$disabled" | grep -qx -- "$svc"; then
            echo "[portal-5]   not starting ${svc} (module disabled)"
            continue
        fi
        start+=("$svc")
    done < <(docker compose $profiles config --services)
    if [ "${#start[@]}" -eq 0 ]; then
        echo "[portal-5]   no compose services to start"
        return 0
    fi
    # shellcheck disable=SC2086
    docker compose $profiles up -d "${start[@]}"
    _portal_module_services --apply --kind compose --stop-only
}

# Every running container must run the image its own reference resolves to. A rebuild
# retags the image and leaves the old container running (2026-11-15); `compose up`
# recreates on a changed image, so a mismatch here is one it could not fix. Run from
# $COMPOSE_DIR so `compose ps` sees this project.
_check_image_freshness() {
    local stale=0 name ref running current running_id current_id
    while IFS= read -r name; do
        [ -n "$name" ] || continue
        ref=$(docker inspect "$name" --format '{{.Config.Image}}' 2>/dev/null) || continue
        running=$(docker inspect "$name" --format '{{.Image}}' 2>/dev/null) || continue
        current=$(docker image inspect "$ref" --format '{{.Id}}' 2>/dev/null) || current=""
        [ -n "$ref" ] && [ -n "$current" ] || continue
        running_id="${running#sha256:}"
        current_id="${current#sha256:}"
        if [ "$running_id" != "$current_id" ]; then
            echo "[portal-5]   ⚠️  ${name}: runs ${running_id:0:12}, but ${ref} resolves to ${current_id:0:12}"
            stale=1
        fi
    done < <(docker compose ps --format '{{.Name}}' 2>/dev/null || true)
    if [ "$stale" -eq 0 ]; then
        echo "[portal-5]   ✅ every container runs its reference's current image"
    else
        echo "[portal-5]      repair: ./launch.sh up (recreates containers whose image changed)"
    fi
}

# ── Sandbox images: what the sandbox/MCPs resolve, and how they are restored ─
# One image per line. `required` is what a running service points at (env
# override, else the compose/service default the code resolves); `all` adds the
# upstream bases the sandbox may pull; `built` is every image launch.sh can
# build, which hygiene must never prune.
_sandbox_images() {
    case "${1:-required}" in
        built)
            printf '%s\n' portal5-pwsh:latest portal5-sandbox-data:latest \
                portal5-attack:latest portal5-binresearch:latest
            ;;
        all)
            _sandbox_images required
            printf '%s\n' "${SANDBOX_BASH_IMAGE:-alpine:latest}" \
                "${SANDBOX_NODE_IMAGE:-node:20-alpine}"
            ;;
        *)
            printf '%s\n' "${SANDBOX_DOCKER_IMAGE:-portal5-sandbox-data:latest}" \
                "${SANDBOX_PS_IMAGE:-portal5-pwsh:latest}" \
                "${BINRESEARCH_IMAGE:-portal5-binresearch:latest}"
            if [ "${SANDBOX_LAB_EXEC:-false}" = "true" ] && [ -n "${SANDBOX_LAB_IMAGE:-}" ]; then
                printf '%s\n' "${SANDBOX_LAB_IMAGE}"
            fi
            ;;
    esac
}

# Build one Portal sandbox/lab image by tag; 1 when launch.sh has no recipe.
_build_portal_image() {
    case "$1" in
        portal5-pwsh:latest)
            docker build -t "$1" -f "$PORTAL_ROOT/Dockerfile.pwsh" "$PORTAL_ROOT" ;;
        portal5-sandbox-data:latest)
            printf 'FROM python:3.11-slim\nRUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*\nRUN pip install --no-cache-dir --upgrade pip setuptools wheel && pip install --no-cache-dir pandas openpyxl pytest\n' \
                | docker build -t "$1" - ;;
        portal5-attack:latest)
            docker build -t "$1" -f "$PORTAL_ROOT/Dockerfile.attack" "$PORTAL_ROOT" ;;
        portal5-binresearch:latest)
            docker build -t "$1" -f "$PORTAL_ROOT/Dockerfile.binresearch" "$PORTAL_ROOT" ;;
        *) return 1 ;;
    esac
}

_dind_has_image() {
    docker exec portal5-dind docker image inspect "$1" >/dev/null 2>&1
}

_load_into_dind() {
    echo "[portal-5] Loading $1 into DinD..."
    docker save "$1" | docker exec -i portal5-dind docker load
}

# Every image the sandbox or a tool MCP launches must exist in DinD before the
# stack is used: build a missing one from its own recipe, then load it. The two
# images `rebuild` owns are required (a failed build stops `up`); an opt-in
# image (attack while lab-exec is on, binresearch) warns instead. With
# --rebuild those two are always rebuilt and reloaded.
_ensure_sandbox_images() {
    local rebuild="${1:-}" ref built
    if [ "$(docker inspect -f '{{.State.Running}}' portal5-dind 2>/dev/null)" != "true" ]; then
        echo "[portal-5] ❌ portal5-dind is not running — sandbox images cannot be verified" >&2
        return 1
    fi
    while IFS= read -r ref; do
        [ -n "$ref" ] || continue
        built=0
        if [ "$rebuild" = "--rebuild" ]; then
            case "$ref" in
                portal5-pwsh:latest|portal5-sandbox-data:latest)
                    _build_portal_image "$ref" || return 1
                    built=1
                    ;;
            esac
        fi
        if [ "$built" -eq 0 ] && ! docker image inspect "$ref" >/dev/null 2>&1; then
            echo "[portal-5] Sandbox image missing: $ref — rebuilding..."
            if ! _build_portal_image "$ref"; then
                case "$ref" in
                    portal5-pwsh:latest|portal5-sandbox-data:latest)
                        echo "[portal-5] ❌ $ref is missing and could not be built" >&2
                        return 1
                        ;;
                    portal5-*)
                        echo "[portal-5] ⚠️  $ref is missing and could not be built" >&2
                        ;;
                esac
                continue
            fi
            built=1
        fi
        if [ "$built" -eq 1 ] || ! _dind_has_image "$ref"; then
            _load_into_dind "$ref" || return 1
        fi
    done < <(_sandbox_images required)
}

# ── Disk hygiene: prune what the started stack no longer uses, report savings ─
# Runs at the end of `up`/`rebuild` and from `./launch.sh prune` (a failed start
# keeps the old images for rollback — the same rule weekly_rebuild.py prunes
# by, via the `up` it calls). Removes superseded Portal images (Portal-owned
# tags no compose service declares, no container references and no sandbox
# role names — e.g. a retired MCP image), dangling images, and build cache
# above DOCKER_BUILD_CACHE_CAP (default 20GB; newest kept) on the host, and
# inside portal5-dind the same, except the images its services and sandbox
# roles need. Then fstrim in
# the Docker Desktop VM returns the freed blocks to the host. Never touches
# volumes or models, never `docker compose down -v`; `docker rmi`/`prune`
# refuse anything a container still references. The emergency levers stay
# manual: `docker system prune -af` and `docker exec portal5-dind docker system
# prune -af`.
_disk_hygiene() {
    local raw_path free_before free_after raw_before raw_after declared in_use keep ref repo removed cache_cap
    raw_path="$HOME/Library/Containers/com.docker.docker/Data/vms/0/data/Docker.raw"
    cache_cap="${DOCKER_BUILD_CACHE_CAP:-20GB}"
    free_before=0; raw_before=0
    free_before="$(df -k / 2>/dev/null | awk 'NR==2 {print $4}')"
    [ -f "$raw_path" ] && raw_before="$(du -k "$raw_path" 2>/dev/null | awk '{print $1}')"

    # Images the sandbox and tool MCPs launch on demand: nothing in compose
    # declares them, so a missing entry here is what a manual prune deletes.
    keep=" $( { _sandbox_images built; _sandbox_images all; } | sort -u | tr '\n' ' ')"
    keep="$keep "

    # Superseded Portal images: compose decides what is current; the declared set
    # is name-only for build: services, so compare repositories. Both channel
    # profiles are passed (the `_do_down` precedent) so a disabled channel's
    # image is still declared — never pruned. An empty set (compose could not
    # render) skips removal — fail safe.
    declared="$(cd "$COMPOSE_DIR" && docker compose --profile telegram --profile slack \
        config --images 2>/dev/null | sed 's/:.*//' | sort -u)"
    in_use="$(docker ps -a --format '{{.Image}}' 2>/dev/null | sort -u)"
    if [ -n "$declared" ]; then
        removed=0
        while IFS=$'\t' read -r ref size; do
            [ -n "$ref" ] || continue
            case "$ref" in portal5-*|portal-5-*) ;; *) continue ;; esac
            repo="${ref%%:*}"
            printf '%s\n' "$declared" | grep -qx -- "$repo" && continue
            case "$keep" in *" $ref "*|*" $repo "*|*" $repo:"*) continue ;; esac
            printf '%s\n' "$in_use" | grep -qx -- "$ref" && continue
            printf '%s\n' "$in_use" | grep -qx -- "$repo" && continue
            echo "[portal-5] 🧹 superseded image: $ref ($size)"
            docker rmi "$ref" >/dev/null 2>&1 && removed=$((removed + 1)) || true
        done < <(docker image ls --format '{{.Repository}}:{{.Tag}}\t{{.Size}}' 2>/dev/null | grep -v '<none>')
        [ "$removed" -gt 0 ] && echo "[portal-5] 🧹 superseded Portal images removed: $removed"
    fi

    docker image prune -f 2>/dev/null | grep -oE 'Total reclaimed space: .*' \
        | sed 's/^Total reclaimed space: /[portal-5] 🧹 host dangling images: /' || true
    docker builder prune -f --max-used-space "$cache_cap" 2>/dev/null | grep -oE 'Total reclaimed space: .*' \
        | sed 's/^Total reclaimed space: /[portal-5] 🧹 host build cache: /' || true

    # Inside portal5-dind: dangling generations + build cache, then tagged images
    # nothing uses except those the compose services and the sandbox roles name
    # (the keep set above: compose image refs, pwsh/attack/binresearch, and the
    # .env overrides of the sandbox image vars).
    if [ "$(docker inspect -f '{{.State.Running}}' portal5-dind 2>/dev/null)" = "true" ]; then
        keep="$keep$(grep -ohE 'portal5-[a-zA-Z0-9._/-]+:[a-zA-Z0-9._-]+' \
            "$PORTAL_ROOT/deploy/portal-5/docker-compose.yml" 2>/dev/null | sort -u | tr '\n' ' ') "
        docker exec portal5-dind docker image prune -f 2>/dev/null | grep -oE 'Total reclaimed space: .*' \
            | sed 's/^Total reclaimed space: /[portal-5] 🧹 dind dangling images: /' || true
        docker exec portal5-dind docker builder prune -f --max-used-space "$cache_cap" 2>/dev/null | grep -oE 'Total reclaimed space: .*' \
            | sed 's/^Total reclaimed space: /[portal-5] 🧹 dind build cache: /' || true
        while IFS= read -r ref; do
            [ -n "$ref" ] || continue
            case "$keep" in *" $ref "*) continue ;; esac
            docker exec portal5-dind docker rmi "$ref" >/dev/null 2>&1 || true
        done < <(docker exec portal5-dind docker image ls --format '{{.Repository}}:{{.Tag}}' 2>/dev/null | grep -v '<none>')
    fi

    # Hand the freed blocks back to the host: trim the VM's data disk
    # (/dev/vda1, ext4 with discard mounted at /var/lib/docker) through the
    # VM's own namespaces. Uses the stack's dind image — no third-party pull.
    if [ -f "$raw_path" ] \
        && [ "$(docker inspect -f '{{.State.Running}}' portal5-dind 2>/dev/null)" = "true" ]; then
        docker run --rm --privileged --pid=host --entrypoint /usr/bin/nsenter portal5-dind:latest \
            -t 1 -m -u -n -i -- fstrim -av 2>/dev/null | sed 's/^/[portal-5] 🧹 fstrim: /' || true
    fi

    free_after=0; raw_after=0
    free_after="$(df -k / 2>/dev/null | awk 'NR==2 {print $4}')"
    [ -f "$raw_path" ] && raw_after="$(du -k "$raw_path" 2>/dev/null | awk '{print $1}')"
    echo "[portal-5] 🧹 $(awk -v a="${free_before:-0}" -v b="${free_after:-0}" \
        'BEGIN{printf "main drive free: %.1f → %.1f GB (Δ%+.1f GB);", a/1048576, b/1048576, (b-a)/1048576}') \
$(awk -v a="${raw_before:-0}" -v b="${raw_after:-0}" \
        'BEGIN{printf "Docker.raw allocated: %.1f → %.1f GB (Δ%+.1f GB)", a/1048576, b/1048576, (b-a)/1048576}')"
}

# ── launchd plists: render the repo template, compare the installed copy ─────
# The venv the oMLX LaunchAgent runs: environment, then repo .env, then the fixed
# default — the same order scripts/omlx-watchdog.sh uses.
_omlx_venv_path() {
    local venv="${OMLX_VENV_PATH:-}"
    if [ -z "$venv" ] && [ -f "${PORTAL_ROOT:-.}/.env" ]; then
        venv="$(grep -m1 '^OMLX_VENV_PATH=' "${PORTAL_ROOT:-.}/.env" 2>/dev/null \
            | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//')"
    fi
    printf '%s' "${venv:-$HOME/omlx-live/venv}"
}

# Render a deploy/launchd template to $2; a token it cannot substitute is an error,
# never a plist with a placeholder left in it.
_render_launchd_plist() {
    local src="$1" dst="$2" tmp
    tmp="$(mktemp "${TMPDIR:-/tmp}/portal5-plist.XXXXXX")" || return 1
    if ! sed -e "s#__PORTAL_ROOT__#${PORTAL_ROOT}#g" \
            -e "s#__HOME__#${HOME}#g" \
            -e "s#__LOG_DIR__#${HOME}/.portal5/logs#g" \
            -e "s#__OMLX_VENV__#$(_omlx_venv_path)#g" \
            "$src" > "$tmp"; then
        rm -f "$tmp"
        return 1
    fi
    if grep -q "__[A-Z0-9_]*__" "$tmp"; then
        rm -f "$tmp"
        return 1
    fi
    mv -f "$tmp" "$dst"
}

# 0 installed plist is byte-identical to the rendered repo copy, 1 differs or is
# missing, 2 the repo copy cannot be rendered for comparison.
_launchd_plist_matches() {
    local label="$1" dst="$2" src tmp rc
    src="$PORTAL_ROOT/deploy/launchd/${label}.plist"
    [ -f "$src" ] || return 2
    [ -f "$dst" ] || return 1
    tmp="$(mktemp "${TMPDIR:-/tmp}/portal5-plist.XXXXXX")" || return 2
    if ! _render_launchd_plist "$src" "$tmp"; then
        rm -f "$tmp"
        return 2
    fi
    if cmp -s "$tmp" "$dst"; then rc=0; else rc=1; fi
    rm -f "$tmp"
    return "$rc"
}

# ── root actions: hand them to the installed dispatcher, never to a prompt ───
# /usr/local/sbin/portal5-root is root-owned and NOPASSWD in sudoers, so `up` and
# the installer hints stay runnable by an agent. Without it, name the sudo form.
_PORTAL5_ROOT_DISPATCHER="${PORTAL5_ROOT_DISPATCHER:-/usr/local/sbin/portal5-root}"

_portal5_root() {  # action, fallback command
    if [ -x "$_PORTAL5_ROOT_DISPATCHER" ]; then
        printf 'sudo -n %s %s' "$_PORTAL5_ROOT_DISPATCHER" "$1"
    else
        printf '%s' "$2"
    fi
}

# ── launchd reload: bootout → wait gone → bootstrap (retry) → verify ────────
# `bootout` returns before launchd has torn the job down; bootstrapping inside
# that window fails with "5: Input/output error" (2026-11-16: install-omlx took
# oMLX down). Every installer reloads through here, and a failed install puts the
# previous plist back rather than leaving the job down.
_launchd_ctl() {  # domain, launchctl args…
    local domain="$1"
    shift
    if [ "$domain" = "system" ] && [ "$(id -u)" -ne 0 ]; then
        sudo launchctl "$@"
    else
        launchctl "$@"
    fi
}

_launchd_job_loaded() {  # domain, label
    _launchd_ctl "$1" print "$1/$2" &>/dev/null
}

_launchd_wait_gone() {  # domain, label, budget_s
    local waited=0
    while _launchd_job_loaded "$1" "$2"; do
        if [ "$waited" -ge "${3:-30}" ]; then
            return 1
        fi
        sleep 1
        waited=$((waited + 1))
    done
    return 0
}

# The bootout/bootstrapping window: launchctl reports exit 5 (EIO) or 37 (EALREADY,
# "Operation already in progress") while the previous job is still tearing down.
_launchd_is_race() {  # exit_code, message
    case "$2" in
        *"error 5"*|*"failed: 5"*|*"Input/output error"*) return 0 ;;
        *"error 37"*|*"failed: 37"*|*"Operation already in progress"*) return 0 ;;
    esac
    [ "$1" -eq 5 ] || [ "$1" -eq 37 ]
}

# Bootstrap, retrying only the teardown race ("5: Input/output error"), with backoff.
_launchd_bootstrap() {  # domain, plist
    local out code attempt=1 delay=1
    while :; do
        out="$(_launchd_ctl "$1" bootstrap "$1" "$2" 2>&1)" && return 0
        code=$?
        if ! _launchd_is_race "$code" "$out"; then
            printf '%s\n' "${out:-launchctl bootstrap failed (exit $code)}" >&2
            return 1
        fi
        if [ "$attempt" -ge 5 ]; then
            printf '%s\n' "${out:-launchctl bootstrap failed (exit $code)}" >&2
            return 1
        fi
        sleep "$delay"
        attempt=$((attempt + 1))
        delay=$((delay * 2))
    done
}


_launchd_serving() {  # domain, label, health_url, health_budget_s
    local waited=0
    while ! _launchd_ctl "$1" print "$1/$2" 2>/dev/null | grep -q "state = running"; do
        if [ "$waited" -ge 10 ]; then
            return 1
        fi
        sleep 1
        waited=$((waited + 1))
    done
    [ -n "$3" ] || return 0
    waited=0
    while :; do
        curl -fsS -m 3 "$3" &>/dev/null 2>&1 && return 0
        if [ "$waited" -ge "${4:-60}" ]; then
            return 1
        fi
        [ "$waited" -eq 0 ] && echo "[portal-5]   … waiting for ${3} (up to ${4:-60}s)"
        sleep 2
        waited=$((waited + 2))
    done
}

# A daemon that publishes one JSON line per connection on a Unix socket is ready
# when a read returns a line, not when the socket file exists (#live 2026-11-16).
_unix_socket_answering() {  # socket_path, budget_s
    local sock="$1" budget="${2:-45}" waited=0 out nc_bin
    nc_bin="$(command -v nc 2>/dev/null || true)"
    nc_bin="${nc_bin:-/usr/bin/nc}"
    while :; do
        out="$(printf '' | "$nc_bin" -U -w 2 "$sock" 2>/dev/null || true)"
        [ -n "$out" ] && return 0
        if [ "$waited" -ge "$budget" ]; then
            return 1
        fi
        [ "$waited" -eq 0 ] && echo "[portal-5]   … waiting for ${sock} (up to ${budget}s)"
        sleep 2
        waited=$((waited + 2))
    done
}

# A previous plist that cannot run (placeholders, or lint-invalid) is not restored.
_launchd_restore() {  # label, plist, domain, previous_plist
    local label="$1" plist="$2" domain="$3" previous="${4:-}"
    if [ -n "$previous" ] && [ -f "$previous" ] \
        && ! grep -q "__[A-Z0-9_]*__" "$previous" \
        && plutil -lint "$previous" >/dev/null 2>&1; then
        cp -f "$previous" "$plist"
        _launchd_ctl "$domain" bootout "$domain/$label" 2>/dev/null || true
        _launchd_wait_gone "$domain" "$label" 30 || true
        if _launchd_bootstrap "$domain" "$plist" && _launchd_serving "$domain" "$label" "" 0; then
            echo "[portal-5]   ↩️  ${label}: restored the previous plist and re-bootstrapped it"
            return 0
        fi
        echo "[portal-5]   ⚠️  ${label}: the previous plist did not load either"
    fi
    return 1
}

_launchd_reload_job() {  # label, plist, domain, [health_url], [previous_plist], [health_budget_s]
    local label="$1" plist="$2" domain="$3" health="${4:-}" previous="${5:-}"
    _launchd_ctl "$domain" bootout "$domain/$label" 2>/dev/null || true
    if ! _launchd_wait_gone "$domain" "$label" 30; then
        echo "[portal-5]   ❌ ${label}: still loaded 30s after bootout — not bootstrapping over it"
    elif _launchd_bootstrap "$domain" "$plist" \
        && _launchd_serving "$domain" "$label" "$health" "${6:-60}"; then
        return 0
    else
        echo "[portal-5]   ❌ ${label}: bootstrap or start failed"
    fi
    _launchd_restore "$label" "$plist" "$domain" "$previous" \
        || echo "[portal-5]   ⚠️  ${label}: service is down; repair: launchctl bootstrap ${domain} ${plist}"
    return 1
}

# A LaunchAgent copied from the template runs nothing; `up` names the installer
# rather than leaving the next login to discover it.
_warn_omlx_plist_drift() {
    [ "$(uname -s)" = "Darwin" ] && [ "$(uname -m)" = "arm64" ] || return 0
    local label="com.portal5.omlx"
    local dst="$HOME/Library/LaunchAgents/${label}.plist"
    # No fixed venv means this host never took the venv cutover; nothing to check.
    [ -x "$(_omlx_venv_path)/bin/python" ] || return 0
    local rc=1
    if [ -f "$dst" ]; then
        if _launchd_plist_matches "$label" "$dst"; then rc=0; else rc=$?; fi
    fi
    case "$rc" in
        0) return 0 ;;
        1) [ -f "$dst" ] \
            && echo "[portal-5]   ⚠️  oMLX LaunchAgent: installed plist differs from the rendered repo copy" \
            || echo "[portal-5]   ⚠️  oMLX LaunchAgent: installed plist missing ($dst)" ;;
        2) return 0 ;;
    esac
    echo "[portal-5]      repair: ./launch.sh install-omlx"
}

# Install one calendar LaunchAgent. Reload when the rendered plist differs:
# launchd keeps the program it bootstrapped, so rewriting the file alone leaves
# the previous command (a full .env source) loaded. Calendar jobs are not
# required to be in state=running. Failures are warnings; `up` continues.
_install_scheduled_agent() {  # label, success message
    local label="$1" ok_msg="$2"
    local src="$PORTAL_ROOT/deploy/launchd/${label}.plist"
    local dst="$HOME/Library/LaunchAgents/${label}.plist"
    local domain="gui/$(id -u)"
    local previous=""
    [ -f "$src" ] && [ "$(uname -s)" = "Darwin" ] || return 0
    mkdir -p "$HOME/.portal5/logs" "$HOME/Library/LaunchAgents"
    if _launchd_plist_matches "$label" "$dst" && _launchd_job_loaded "$domain" "$label"; then
        return 0
    fi
    if [ -f "$dst" ]; then
        previous="$(mktemp "${TMPDIR:-/tmp}/portal5-plist-previous.XXXXXX")"
        cp -f "$dst" "$previous"
    fi
    if ! _render_launchd_plist "$src" "$dst" || ! plutil -lint "$dst" >/dev/null; then
        [ -n "$previous" ] && cp -f "$previous" "$dst"
        rm -f "$previous"
        echo "[portal-5]   ⚠️  ${label}: rendered plist failed lint"
        return 0
    fi
    _launchd_ctl "$domain" bootout "$domain/$label" 2>/dev/null || true
    if _launchd_wait_gone "$domain" "$label" 30 \
        && _launchd_bootstrap "$domain" "$dst" \
        && _launchd_job_loaded "$domain" "$label"; then
        rm -f "$previous"
        echo "$ok_msg"
        return 0
    fi
    echo "[portal-5]   ⚠️  ${label}: launchd registration failed"
    _launchd_restore "$label" "$dst" "$domain" "$previous" || true
    rm -f "$previous"
    return 0
}

# ── Auto-start native services if installed but not running ─────────────────
_ensure_native_services() {
    local ARCH
    ARCH=$(uname -m)
    echo "[portal-5] Checking native services..."

    # ── Ollama ───────────────────────────────────────────────────────────────
    # Apple Silicon runs the pinned build (`com.portal5.ollama`, a system
    # LaunchDaemon at /Library/LaunchDaemons/) — NOT Homebrew's `ollama`
    # (disabled 2026-08-10, ships below OLLAMA_MIN_VERSION). Detection and
    # restart both go through the LaunchDaemon/API, never `command -v ollama`
    # or `brew services` — PATH can silently resolve to a stale reinstall.
    if [ "$ARCH" = "arm64" ] && [ -f /Library/LaunchDaemons/com.portal5.ollama.plist ]; then
        if ! curl -s http://localhost:11434/api/tags &>/dev/null 2>&1; then
            echo "[portal-5]   Ollama not responding — restarting com.portal5.ollama..."
            sudo -n /bin/launchctl kickstart -k system/com.portal5.ollama &>/dev/null || true
            local retries=10
            while [ "$retries" -gt 0 ]; do
                sleep 1
                if curl -s http://localhost:11434/api/tags &>/dev/null 2>&1; then
                    echo "[portal-5]   ✅ Ollama started"
                    break
                fi
                retries=$((retries - 1))
            done
            if [ "$retries" -eq 0 ]; then
                echo "[portal-5]   ⚠️  Ollama did not respond after 10s — check:"
                echo "[portal-5]      sudo launchctl print system/com.portal5.ollama"
            fi
        else
            echo "[portal-5]   ✅ Ollama: running"
        fi
    elif command -v ollama &>/dev/null; then
        if ! curl -s http://localhost:11434/api/tags &>/dev/null 2>&1; then
            echo "[portal-5]   Ollama installed but not running — starting..."
            # Linux: start as background process
            mkdir -p "$HOME/.portal5/logs"
            OLLAMA_MODELS="${OLLAMA_MODELS:-$HOME/.ollama/models}" nohup ollama serve > "$HOME/.portal5/logs/ollama.log" 2>&1 &
            local retries=10
            while [ "$retries" -gt 0 ]; do
                sleep 1
                if curl -s http://localhost:11434/api/tags &>/dev/null 2>&1; then
                    echo "[portal-5]   ✅ Ollama started"
                    break
                fi
                retries=$((retries - 1))
            done
            if [ "$retries" -eq 0 ]; then
                echo "[portal-5]   ⚠️  Ollama did not respond after 10s"
            fi
        else
            echo "[portal-5]   ✅ Ollama: running"
        fi
    fi

    # ── oMLX inference server (host-native, :8085) ──────────────────────────
    # oMLX is managed by the fixed-path Portal LaunchAgent (com.portal5.omlx).
    local _omlx_venv
    _omlx_venv="$(_omlx_venv_path)"
    local _omlx_venv_active=false
    local _omlx_service_domain="gui/$(id -u)"
    if [ -x "$_omlx_venv/bin/python" ] \
        && launchctl print "${_omlx_service_domain}/com.portal5.omlx" &>/dev/null; then
        _omlx_venv_active=true
    fi
    if [ "$ARCH" = "arm64" ] && [ "$_omlx_venv_active" = true ]; then
        # oMLX caps every request at settings.json `sampling.max_context_window`
        # regardless of the per-request context — a stale 32768 there silently
        # truncated the auto-coding / laguna / heavy lanes below the context
        # config/portal.yaml grants them (up to 262144). Raise the floor to the
        # fleet's largest declared window; restart only if we actually changed it.
        _omlx_settings="$HOME/.omlx/settings.json"
        if [ -f "$_omlx_settings" ] && python3 - "$_omlx_settings" <<'PY'
import json, sys
FLOOR = 262144
p = sys.argv[1]
d = json.load(open(p))
s = d.setdefault("sampling", {})
changed = False
for k in ("max_context_window", "max_tokens"):
    if int(s.get(k, 0) or 0) < FLOOR:
        s[k] = FLOOR
        changed = True
if changed:
    json.dump(d, open(p, "w"), indent=2)
sys.exit(0 if changed else 1)
PY
        then
            echo "[portal-5]   oMLX settings.json context window raised to 262144 — restarting..."
            launchctl kickstart -k "${_omlx_service_domain}/com.portal5.omlx" &>/dev/null || true
        fi
        local _omlx_api_key="${OMLX_API_KEY:-$(grep -m1 '^OMLX_API_KEY=' "${PORTAL_ROOT:-.}/.env" 2>/dev/null | cut -d= -f2-)}"
        local -a _omlx_auth=()
        if [ -n "$_omlx_api_key" ]; then
            _omlx_auth=(-H "Authorization: Bearer $_omlx_api_key")
        fi
        if curl -fsS -m 5 "${_omlx_auth[@]+"${_omlx_auth[@]}"}" "http://127.0.0.1:8085/v1/models" &>/dev/null 2>&1; then
            echo "[portal-5]   ✅ oMLX: running on :8085"
        else
            echo "[portal-5]   oMLX not answering on :8085 — restarting service..."
            launchctl kickstart -k "${_omlx_service_domain}/com.portal5.omlx" &>/dev/null || true
        fi

        local _omlx_wd_label="com.portal5.omlx-watchdog"
        local _omlx_wd_src="$PORTAL_ROOT/deploy/launchd/${_omlx_wd_label}.plist"
        local _omlx_wd_dst="$HOME/Library/LaunchAgents/${_omlx_wd_label}.plist"
        local _omlx_wd_domain="gui/$(id -u)"
        if [ -f "$_omlx_wd_src" ]; then
            mkdir -p "$HOME/.portal5/logs" "$HOME/Library/LaunchAgents"
            sed -e "s#__PORTAL_ROOT__#${PORTAL_ROOT}#g" \
                -e "s#__LOG_DIR__#${HOME}/.portal5/logs#g" \
                "$_omlx_wd_src" > "$_omlx_wd_dst"
            if ! launchctl print "${_omlx_wd_domain}/${_omlx_wd_label}" &>/dev/null 2>&1; then
                launchctl bootstrap "$_omlx_wd_domain" "$_omlx_wd_dst" &>/dev/null \
                    && echo "[portal-5]   ✅ oMLX watchdog: launchd supervision enabled (120s interval)" \
                    || echo "[portal-5]   ⚠️  oMLX watchdog: launchd registration failed"
            fi
        fi
    fi

    _warn_omlx_plist_drift

    # ── powermetrics energy collector (root LaunchDaemon) ──────────────────
    # The pipeline's energy accounting reads /tmp/portal5-powermetrics.sock from a
    # root LaunchDaemon. `up` cannot reinstall it without sudo, so it reports a
    # broken or stale install instead of letting the stack start blind.
    local _pm_label="com.portal5.powermetrics"
    local _pm_src="$PORTAL_ROOT/deploy/launchd/${_pm_label}.plist"
    local _pm_dst="/Library/LaunchDaemons/${_pm_label}.plist"
    if [ "$ARCH" = "arm64" ] && [ -f "$_pm_dst" ] && [ -f "$_pm_src" ]; then
        local _pm_problem=""
        if ! _launchd_plist_matches "$_pm_label" "$_pm_dst"; then
            _pm_problem="installed plist differs from the repo copy"
        elif ! cmp -s "$PORTAL_ROOT/scripts/portal5-powermetrics.py" /usr/local/libexec/portal5-powermetrics; then
            _pm_problem="installed daemon script differs from the repo copy"
        elif ! _unix_socket_answering /tmp/portal5-powermetrics.sock 15; then
            _pm_problem="daemon is not answering"
        fi
        if [ -z "$_pm_problem" ]; then
            echo "[portal-5]   ✅ powermetrics: running (energy accounting live)"
        else
            echo "[portal-5]   ⚠️  powermetrics: $_pm_problem — energy accounting degraded"
            echo "[portal-5]      repair: $(_portal5_root install-powermetrics 'sudo ./launch.sh install-powermetrics')"
        fi
    fi

    # ── Host ML footprint watchdog (always-on, services-only) ──────────────
    # Per-service phys_footprint ceilings from scripts/memory_safety_watch.py
    # (measured -> restart, provisional -> log-only). No swap trip, no
    # test-client kills, no model unloads — that stays the on-demand mode.
    local _hmw_label="com.portal5.host-ml-watch"
    local _hmw_src="$PORTAL_ROOT/deploy/launchd/${_hmw_label}.plist"
    local _hmw_dst="$HOME/Library/LaunchAgents/${_hmw_label}.plist"
    if [ -f "$_hmw_src" ] && [ "$(uname -s)" = "Darwin" ]; then
        mkdir -p "$HOME/.portal5/logs" "$HOME/Library/LaunchAgents"
        sed -e "s#__PORTAL_ROOT__#${PORTAL_ROOT}#g" \
            -e "s#__LOG_DIR__#${HOME}/.portal5/logs#g" \
            "$_hmw_src" > "$_hmw_dst"
        if ! launchctl print "gui/$(id -u)/${_hmw_label}" &>/dev/null 2>&1; then
            launchctl bootstrap "gui/$(id -u)" "$_hmw_dst" &>/dev/null \
                && echo "[portal-5]   ✅ host ML watchdog: always-on footprint ceilings enabled (30s interval)" \
                || echo "[portal-5]   ⚠️  host ML watchdog: launchd registration failed"
        fi
    fi

    # Calendar jobs reload when the rendered plist differs. A loaded job keeps
    # the program launchd bootstrapped, so a rewritten file alone does not drop
    # a `.env` source. See scripts/engine_autoupdate.py and the sibling jobs.
    _install_scheduled_agent com.portal5.engine-update \
        "[portal-5]   ✅ engine auto-update: daily contract-gated job enabled"
    _install_scheduled_agent com.portal5.image-update \
        "[portal-5]   ✅ image security update: daily job enabled"
    _install_scheduled_agent com.portal5.security-update \
        "[portal-5]   ✅ security upgrades: weekly job enabled"
    _install_scheduled_agent com.portal5.security-sweep \
        "[portal-5]   ✅ weekly security sweep: launchd job enabled"
    _install_scheduled_agent com.portal5.model-update \
        "[portal-5]   ✅ model refresh: weekly replace job enabled"
    _install_scheduled_agent com.portal5.weekly-rebuild \
        "[portal-5]   ✅ weekly rebuild: Sunday down/up job enabled"
    _install_scheduled_agent com.portal5.update-check \
        "[portal-5]   ✅ update check: weekly upstream report enabled"

    _install_log_rotation_agent

    # Host MCPs follow module state. Ollama, oMLX, and the maintenance jobs above
    # stay unconditional: they are not module services.
    echo "[portal-5] Reconciling host services to module state..."
    _portal_module_services --apply --kind host

}

# ── Teardown helper (shared by 'down' and the pre-start phase of 'up') ────────
_do_down() {
    # $1 == "stack-only" → stop Docker only; leave host-native jobs running.
    # `up` uses this: host jobs are reconciled idempotently afterward by
    # `_portal_module_services --apply --kind host`, which restarts only
    # unhealthy services — a full bootout here would SIGTERM every host MCP
    # and reopen the ECONNREFUSED window (2026-11-16 up-health gate).
    local _mode="${1:-full}"
    # ── Stop Docker stack ─────────────────────────────────────────────────
    # --profile telegram/slack must be passed even when those tokens aren't
    # configured: `down` only tears down services in the active profile set,
    # so without these flags the profiled portal-slack/portal-telegram
    # containers are silently left running/exited and orphaned across a
    # Docker daemon restart (stale network reference, fails to start on
    # next `up`). Safe to pass unconditionally — a no-op if absent.
    cd "$COMPOSE_DIR"
    docker compose --profile telegram --profile slack down
    echo "[portal-5] Docker stack stopped."
    if [ "$_mode" = "stack-only" ]; then
        return 0
    fi

    # ── Stop native macOS services (MLX image/video, Music MCP, Speech) ──────
    # These run outside Docker and must be stopped explicitly.
    # Uses launchctl if the service is registered, falls back to pkill.
    if [ "$(uname -s)" = "Darwin" ]; then
        # MLX image/video generation MCPs (:8933 / :8935)
        launchctl stop com.portal5.mflux 2>/dev/null || true
        launchctl stop com.portal5.video-mlx 2>/dev/null || true

        launchctl stop com.portal5.music 2>/dev/null || true
        launchctl stop com.portal5.music-minimax 2>/dev/null || true
        launchctl stop com.portal5.music-ace-mcp 2>/dev/null || true
        launchctl stop com.portal5.acestep-server 2>/dev/null || true
        echo "[portal-5] Music MCP stopped (com.portal5.music; retired labels stopped if still loaded)."

        # MLX Speech (:8918) — launchd-supervised; the pid-file branch is the
        # pre-supervision fallback for a host that still has one lying around.
        if launchctl print "gui/$(id -u)/com.portal5.mlx-speech" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.mlx-speech" 2>/dev/null || true
            rm -f /tmp/portal-mlx-speech.pid
            echo "[portal-5] MLX Speech stopped (launchd)."
        elif [ -f /tmp/portal-mlx-speech.pid ] && kill -0 "$(cat /tmp/portal-mlx-speech.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-mlx-speech.pid)" 2>/dev/null || true
            rm -f /tmp/portal-mlx-speech.pid
            echo "[portal-5] MLX Speech stopped."
        else
            echo "[portal-5] MLX Speech: not running (nothing to stop)."
        fi

        # VL retrieval (:8942) — launchd-supervised; KeepAlive must be torn down
        # or it restarts the server the moment we kill it.
        if launchctl print "gui/$(id -u)/com.portal5.vl-retrieval" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.vl-retrieval" 2>/dev/null || true
            rm -f /tmp/portal-vl-retrieval.pid
            echo "[portal-5] VL retrieval stopped (launchd)."
        elif pgrep -f "scripts/vl-retrieval-server.py" >/dev/null 2>&1; then
            pkill -f "scripts/vl-retrieval-server.py" 2>/dev/null || true
            echo "[portal-5] VL retrieval stopped."
        else
            echo "[portal-5] VL retrieval: not running (nothing to stop)."
        fi

        # EmbeddingGemma 2 platform embedder (:8946) — launchd KeepAlive must be
        # torn down or it restarts the server the moment it is killed.
        if launchctl print "gui/$(id -u)/com.portal5.eg2-embedding" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.eg2-embedding" 2>/dev/null || true
            rm -f /tmp/portal-eg2-embedding.pid
            echo "[portal-5] EG2 embedder stopped (launchd)."
        elif pgrep -f "scripts/eg2-embedding-server.py" >/dev/null 2>&1; then
            pkill -f "scripts/eg2-embedding-server.py" 2>/dev/null || true
            echo "[portal-5] EG2 embedder stopped."
        fi

        # MLX Transcribe (:8924)
        if launchctl print "gui/$(id -u)/com.portal5.mlx-transcribe" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.mlx-transcribe" 2>/dev/null || true
            rm -f /tmp/portal-mlx-transcribe.pid
            echo "[portal-5] MLX Transcribe stopped (launchd)."
        elif [ -f /tmp/portal-mlx-transcribe.pid ] && kill -0 "$(cat /tmp/portal-mlx-transcribe.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-mlx-transcribe.pid)" 2>/dev/null || true
            rm -f /tmp/portal-mlx-transcribe.pid
            echo "[portal-5] MLX Transcribe stopped."
        else
            echo "[portal-5] MLX Transcribe: not running (nothing to stop)."
        fi

        # Pipeline MCP (:8928)
        if launchctl print "gui/$(id -u)/com.portal5.pipeline-mcp" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.pipeline-mcp" 2>/dev/null || true
            rm -f /tmp/portal-pipeline-mcp.pid
            echo "[portal-5] Pipeline MCP stopped (launchd)."
        elif [ -f /tmp/portal-pipeline-mcp.pid ] && kill -0 "$(cat /tmp/portal-pipeline-mcp.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-pipeline-mcp.pid)" 2>/dev/null || true
            rm -f /tmp/portal-pipeline-mcp.pid
            echo "[portal-5] Pipeline MCP stopped."
        else
            echo "[portal-5] Pipeline MCP: not running (nothing to stop)."
        fi

        # MITRE MCP (:8929)
        if launchctl print "gui/$(id -u)/com.portal5.mitre-mcp" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.mitre-mcp" 2>/dev/null || true
            rm -f /tmp/portal-mitre-mcp.pid
            echo "[portal-5] MITRE MCP stopped (launchd)."
        elif [ -f /tmp/portal-mitre-mcp.pid ] && kill -0 "$(cat /tmp/portal-mitre-mcp.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-mitre-mcp.pid)" 2>/dev/null || true
            rm -f /tmp/portal-mitre-mcp.pid
            echo "[portal-5] MITRE MCP stopped."
        else
            echo "[portal-5] MITRE MCP: not running (nothing to stop)."
        fi

        # Detections MCP (:8932)
        if launchctl print "gui/$(id -u)/com.portal5.detections-mcp" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.detections-mcp" 2>/dev/null || true
            rm -f /tmp/portal-detections-mcp.pid
            echo "[portal-5] Detections MCP stopped (launchd)."
        elif [ -f /tmp/portal-detections-mcp.pid ] && kill -0 "$(cat /tmp/portal-detections-mcp.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-detections-mcp.pid)" 2>/dev/null || true
            rm -f /tmp/portal-detections-mcp.pid
            echo "[portal-5] Detections MCP stopped."
        else
            echo "[portal-5] Detections MCP: not running (nothing to stop)."
        fi

        # Wiki MCP (:8931)
        if launchctl print "gui/$(id -u)/com.portal5.wiki-mcp" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.wiki-mcp" 2>/dev/null || true
            rm -f /tmp/portal-wiki-mcp.pid
            echo "[portal-5] Wiki MCP stopped (launchd)."
        elif [ -f /tmp/portal-wiki-mcp.pid ] && kill -0 "$(cat /tmp/portal-wiki-mcp.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-wiki-mcp.pid)" 2>/dev/null || true
            rm -f /tmp/portal-wiki-mcp.pid
            echo "[portal-5] Wiki MCP stopped."
        else
            echo "[portal-5] Wiki MCP: not running (nothing to stop)."
        fi

        # Vulnintel MCP (:8934)
        if launchctl print "gui/$(id -u)/com.portal5.vulnintel-mcp" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.vulnintel-mcp" 2>/dev/null || true
            rm -f /tmp/portal-vulnintel-mcp.pid
            echo "[portal-5] Vulnintel MCP stopped (launchd)."
        elif [ -f /tmp/portal-vulnintel-mcp.pid ] && kill -0 "$(cat /tmp/portal-vulnintel-mcp.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-vulnintel-mcp.pid)" 2>/dev/null || true
            rm -f /tmp/portal-vulnintel-mcp.pid
            echo "[portal-5] Vulnintel MCP stopped."
        else
            echo "[portal-5] Vulnintel MCP: not running (nothing to stop)."
        fi

        # ICS/OT MCP (:8936)
        if launchctl print "gui/$(id -u)/com.portal5.icsot-mcp" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.icsot-mcp" 2>/dev/null || true
            rm -f /tmp/portal-icsot-mcp.pid
            echo "[portal-5] ICS/OT MCP stopped (launchd)."
        elif [ -f /tmp/portal-icsot-mcp.pid ] && kill -0 "$(cat /tmp/portal-icsot-mcp.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-icsot-mcp.pid)" 2>/dev/null || true
            rm -f /tmp/portal-icsot-mcp.pid
            echo "[portal-5] ICS/OT MCP stopped."
        else
            echo "[portal-5] ICS/OT MCP: not running (nothing to stop)."
        fi

        # Compliance MCP (:8937)
        if launchctl print "gui/$(id -u)/com.portal5.compliance-mcp" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.compliance-mcp" 2>/dev/null || true
            rm -f /tmp/portal-compliance-mcp.pid
            echo "[portal-5] Compliance MCP stopped (launchd)."
        elif [ -f /tmp/portal-compliance-mcp.pid ] && kill -0 "$(cat /tmp/portal-compliance-mcp.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-compliance-mcp.pid)" 2>/dev/null || true
            rm -f /tmp/portal-compliance-mcp.pid
            echo "[portal-5] Compliance MCP stopped."
        else
            echo "[portal-5] Compliance MCP: not running (nothing to stop)."
        fi

        # Compliance evaluation instance (:8948)
        if launchctl print "gui/$(id -u)/com.portal5.compliance-mcp-eval" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.compliance-mcp-eval" 2>/dev/null || true
            echo "[portal-5] Compliance evaluation instance stopped (launchd)."
        fi

        # Detection MCP (:8938)
        if launchctl print "gui/$(id -u)/com.portal5.detection-mcp" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.detection-mcp" 2>/dev/null || true
            rm -f /tmp/portal-detection-mcp.pid
            echo "[portal-5] Detection MCP stopped (launchd)."
        elif [ -f /tmp/portal-detection-mcp.pid ] && kill -0 "$(cat /tmp/portal-detection-mcp.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-detection-mcp.pid)" 2>/dev/null || true
            rm -f /tmp/portal-detection-mcp.pid
            echo "[portal-5] Detection MCP stopped."
        else
            echo "[portal-5] Detection MCP: not running (nothing to stop)."
        fi

        # Data MCP (:8939)
        if launchctl print "gui/$(id -u)/com.portal5.data-mcp" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.data-mcp" 2>/dev/null || true
            rm -f /tmp/portal-data-mcp.pid
            echo "[portal-5] Data MCP stopped (launchd)."
        elif [ -f /tmp/portal-data-mcp.pid ] && kill -0 "$(cat /tmp/portal-data-mcp.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-data-mcp.pid)" 2>/dev/null || true
            rm -f /tmp/portal-data-mcp.pid
            echo "[portal-5] Data MCP stopped."
        else
            echo "[portal-5] Data MCP: not running (nothing to stop)."
        fi

        # Network Forensics MCP (:8941)
        if launchctl print "gui/$(id -u)/com.portal5.netforensics-mcp" &>/dev/null 2>&1; then
            launchctl bootout "gui/$(id -u)/com.portal5.netforensics-mcp" 2>/dev/null || true
            rm -f /tmp/portal-netforensics-mcp.pid
            echo "[portal-5] Network Forensics MCP stopped (launchd)."
        elif [ -f /tmp/portal-netforensics-mcp.pid ] && kill -0 "$(cat /tmp/portal-netforensics-mcp.pid)" 2>/dev/null; then
            kill "$(cat /tmp/portal-netforensics-mcp.pid)" 2>/dev/null || true
            rm -f /tmp/portal-netforensics-mcp.pid
            echo "[portal-5] Network Forensics MCP stopped."
        else
            echo "[portal-5] Network Forensics MCP: not running (nothing to stop)."
        fi

    fi
}

# ── Port pre-flight check ───────────────────────────────────────────────────
_check_ports() {
    echo "[portal-5] Checking for port conflicts..."
    local FAILED=0

    # Check if a port is in use. Prints owning process if found.
    # Usage: _port_check <port> <service_name> [skip_if_profile_absent]
    _port_check() {
        local port="$1"
        local name="$2"
        local in_use=0

        # Primary check: try connecting
        if command -v nc &>/dev/null; then
            nc -z 127.0.0.1 "$port" 2>/dev/null && in_use=1
        else
            # bash built-in /dev/tcp fallback — works without nc
            (echo >/dev/tcp/127.0.0.1/"$port") 2>/dev/null && in_use=1 || true
        fi

        if [ "$in_use" -eq 1 ]; then
            echo "  ❌ Port $port ($name) is already in use"
            # Show which process owns it
            if command -v lsof &>/dev/null; then
                local owner
                owner=$(lsof -ti :"$port" 2>/dev/null | head -1)
                if [ -n "$owner" ]; then
                    local proc
                    proc=$(ps -p "$owner" -o comm= 2>/dev/null || echo "PID $owner")
                    echo "     └─ Owned by: $proc (PID $owner)"
                    echo "     └─ To free:  kill $owner"
                fi
            elif command -v ss &>/dev/null; then
                ss -tlnp "sport = :$port" 2>/dev/null | tail -1 | awk '{print "     └─ " $0}'
            fi
            FAILED=1
        else
            echo "  ✅ Port $port ($name) is free"
        fi
    }

    # Core services — always checked
    _port_check 8080  "Open WebUI"
    _port_check 9099  "Portal Pipeline"
    _port_check 8088  "SearXNG"
    _port_check 9090  "Prometheus"
    _port_check 3000  "Grafana"

    # MCP servers — use env overrides if set
    _port_check "${DOCUMENTS_HOST_PORT:-8913}"  "MCP Documents"
    # Music MCP runs natively on macOS — skip Docker port conflict check
    if [ "$(uname -m)" != "arm64" ]; then
        _port_check "${MUSIC_MCP_PORT:-8912}"  "MCP Music"
    fi
    _port_check "${TTS_HOST_PORT:-8916}"        "MCP TTS"
    _port_check "${WHISPER_HOST_PORT:-8915}"    "MCP Whisper"
    _port_check "${SANDBOX_HOST_PORT:-8914}"    "MCP Sandbox"
    # MLX image/video MCPs run host-native under launchd when installed, and
    # `up` starts them (via _ensure_native_services) *before* this check runs —
    # so a healthy /health response means it's our own service, not a squatter.
    if [ -f "$HOME/.portal5/mflux/.venv/bin/python" ]; then
        if curl -s "http://localhost:${MFLUX_MCP_PORT:-8933}/health" &>/dev/null 2>&1; then
            echo "  ✅ Port ${MFLUX_MCP_PORT:-8933} (MCP MFLUX (image)) — launchd-managed native server"
        else
            _port_check "${MFLUX_MCP_PORT:-8933}" "MCP MFLUX (image)"
        fi
    fi
    if [ -f "$HOME/.portal5/video-mlx/ltx-2-mlx/.venv/bin/python" ]; then
        if curl -s "http://localhost:${VIDEO_MLX_MCP_PORT:-8935}/health" &>/dev/null 2>&1; then
            echo "  ✅ Port ${VIDEO_MLX_MCP_PORT:-8935} (MCP video-mlx) — launchd-managed native server"
        else
            _port_check "${VIDEO_MLX_MCP_PORT:-8935}" "MCP video-mlx"
        fi
    fi
    # The EmbeddingGemma 2 embedder is launchd-managed and intentionally owns its port.
    if [ "$(uname -m)" = "arm64" ] && launchctl list com.portal5.eg2-embedding 2>/dev/null | grep -q '"PID"'; then
        echo "  ✅ Port ${EG2_PORT:-8946} (EG2 embedding) — launchd-managed native server"
    else
        _port_check "${EG2_PORT:-8946}"  "EG2 embedding"
    fi
    _port_check "${SECURITY_HOST_PORT:-8919}"   "MCP Security"

    # MLX Speech (port 8918) — only check if installed
    if python3 -c "import mlx_audio" &>/dev/null 2>&1; then
        if curl -s "http://localhost:8918/health" &>/dev/null 2>&1; then
            echo "  ✅ Port 8918 (MLX Speech) — already responding"
        else
            _port_check 8918   "MLX Speech (Qwen3-TTS + Qwen3-ASR)"
        fi
    fi

    # Ollama (Docker profile) — only check if explicitly using docker-ollama
    # Native Ollama on 11434 is expected and correct for the default setup
    if echo "${COMPOSE_PROFILES:-}" | grep -q "docker-ollama"; then
        _port_check 11434 "Ollama (Docker profile — conflicts with native Ollama)"
    fi

    if [ "$FAILED" -eq 1 ]; then
        echo ""
        echo "[portal-5] ❌ Port conflict(s) detected — cannot start safely."
        echo ""
        echo "  Options:"
        echo "  1. Stop the conflicting process (see 'kill <PID>' above)"
        echo "  2. If it's a previous Portal 5 stack:  ./launch.sh down"
        echo "     Note: 'down' also stops native Speech (:8918) and the MLX image/video MCPs"
        echo "  3. If it's a different service, override the port in .env:"
        echo "     e.g.:  DOCUMENTS_HOST_PORT=9013  (for MCP Documents)"
        echo "     All overrideable ports are documented in .env.example"
        echo ""
        exit 1
    fi

    echo "[portal-5] ✅ All ports are free."
}

# ── First-run bootstrap ───────────────────────────────────────────────────────
bootstrap_secrets() {
    local env_file="$1"
    local changed=0

    # Replace CHANGEME placeholders with generated secrets
    local tmp
    tmp=$(mktemp)
    cp "$env_file" "$tmp"

    if grep -q "^PIPELINE_API_KEY=CHANGEME" "$tmp"; then
        local key; key=$(generate_secret)
        sed -i.bak "s|^PIPELINE_API_KEY=CHANGEME|PIPELINE_API_KEY=$key|" "$tmp"
        echo "[portal-5] Generated PIPELINE_API_KEY"
        changed=1
    fi

    if grep -qE "^WEBUI_SECRET_KEY=CHANGEME(-AUTOGEN)?$" "$tmp"; then
        local key; key=$(generate_secret)
        sed -i.bak "s|^WEBUI_SECRET_KEY=CHANGEME.*|WEBUI_SECRET_KEY=$key|" "$tmp"
        echo "[portal-5] Generated WEBUI_SECRET_KEY"
        changed=1
    fi

    if grep -q "^OPENWEBUI_ADMIN_PASSWORD=CHANGEME" "$tmp"; then
        local pass; pass=$(generate_secret)
        sed -i.bak "s|^OPENWEBUI_ADMIN_PASSWORD=CHANGEME|OPENWEBUI_ADMIN_PASSWORD=$pass|" "$tmp"
        echo "[portal-5] Generated OPENWEBUI_ADMIN_PASSWORD"
        echo ""
        echo "  ╔══════════════════════════════════════════════════════╗"
        echo "  ║  First-run credentials (save these now)              ║"
        echo "  ║                                                      ║"
        echo "  ║  Open WebUI: http://localhost:8080                   ║"
        printf "  ║  Email:    %-41s ║\n" "$(grep "^OPENWEBUI_ADMIN_EMAIL=" "$tmp" | cut -d= -f2)"
        printf "  ║  Password: %-41s ║\n" "$pass"
        echo "  ╚══════════════════════════════════════════════════════╝"
        echo ""
        changed=1
    fi

    if grep -q "^SEARXNG_SECRET_KEY=CHANGEME" "$tmp"; then
        local key; key=$(generate_secret)
        sed -i.bak "s|^SEARXNG_SECRET_KEY=CHANGEME|SEARXNG_SECRET_KEY=$key|" "$tmp"
        echo "[portal-5] Generated SEARXNG_SECRET_KEY"
        changed=1
    fi

    if grep -q "^GRAFANA_PASSWORD=CHANGEME" "$tmp"; then
        local key; key=$(generate_secret | head -c 20)
        sed -i.bak "s|^GRAFANA_PASSWORD=CHANGEME|GRAFANA_PASSWORD=$key|" "$tmp"
        echo "[portal-5] Generated GRAFANA_PASSWORD"
        changed=1
    fi

    # Clean up sed backup files
    rm -f "${tmp}.bak"

    if [ $changed -eq 1 ]; then
        cp "$tmp" "$env_file"
        echo "[portal-5] Secrets written to .env"
    fi
    rm -f "$tmp"
}

# ── Admin API token helper ────────────────────────────────────────────────────
get_admin_token() {
    # Returns a JWT token for the admin account
    # Reads credentials from .env
    local url="${OPENWEBUI_URL:-http://localhost:8080}"
    local email="${OPENWEBUI_ADMIN_EMAIL:-admin@portal.local}"
    local pass="${OPENWEBUI_ADMIN_PASSWORD:-}"

    if [ -z "$pass" ]; then
        echo "ERROR: OPENWEBUI_ADMIN_PASSWORD not set in .env" >&2
        exit 1
    fi

    local _auth_json
    _auth_json=$(curl -s -X POST "$url/api/v1/auths/signin" \
        -H "Content-Type: application/json" \
        -d "{\"email\":\"$email\",\"password\":\"$pass\"}" \
        2>/dev/null)
    _json_get "$_auth_json" '.token // ""' "d.get('token','')" ""
}

# ── Status display ─────────────────────────────────────────────────────────
_cmd_status() {
    local ARCH
    ARCH=$(uname -m)

    _svc_icon() {
        case "$1" in
            healthy)  echo "✅" ;;
            running)  echo "✅" ;;
            starting) echo "⏳" ;;
            *)        echo "❌" ;;
        esac
    }

    echo ""
    echo "  Portal 5 — System Status"
    echo "  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    echo "  MODULE SERVICES"
    _portal_module_services --status || echo "    module service status unavailable"
    echo ""

    # ── Stack services ────────────────────────────────────────────────────────
    echo "  STACK SERVICES"
    # Build status table: python3 looks up health per container name
    _stack_status() {
        cd "$COMPOSE_DIR" && docker compose ps --format json 2>/dev/null | python3 -c "
import json, sys
health = {}
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        d = json.loads(line)
        h = d.get('Health','') or ('running' if 'Up' in d.get('Status','') else 'stopped')
        health[d['Name']] = h
    except: pass

rows = [
    ('portal5-open-webui',    'Open WebUI',           'http://localhost:8080'),
    ('portal5-pipeline',      'Portal Pipeline',      'http://localhost:9099'),
    ('portal5-searxng',       'SearXNG',              'http://localhost:8088'),
    ('portal5-prometheus',    'Prometheus',           'http://localhost:9090'),
    ('portal5-grafana',       'Grafana',              'http://localhost:3000'),
    ('portal5-mcp-documents', 'MCP Documents',        ':8913'),
    ('portal5-mcp-tts',       'MCP TTS',              ':8916'),
    ('portal5-mcp-whisper',   'MCP Whisper',          ':8915'),
    ('portal5-mcp-sandbox',   'MCP Code Sandbox',     ':8914'),
    ('portal5-mcp-security',  'MCP Security',         ':8919'),
    ('portal5-browser',       'MCP Browser (Obscura)',   ':8923'),
    ('portal5-mcp-research',  'MCP Research',         ':8922'),
    ('portal5-mcp-memory',    'MCP Memory',           ':8920'),
    ('portal5-mcp-rag',       'MCP RAG',              ':8921'),
    ('portal5-mcp-cad-render','MCP CAD Render',       ':8926'),
]
icons = {'healthy': '✅', 'running': '✅', 'starting': '⏳'}
for key, label, url in rows:
    h = health.get(key, 'stopped')
    icon = icons.get(h, '❌')
    print(f'    {icon}  {label:<28} {url}')
" 2>/dev/null
    }
    _stack_status
    echo ""

    # ── Native services ───────────────────────────────────────────────────────
    if [ "$ARCH" = "arm64" ]; then
        echo "  NATIVE SERVICES (host)"

        if python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:11434/api/tags', timeout=2)" &>/dev/null 2>&1; then
            _OV=$(curl -s http://localhost:11434/api/version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
            printf "    ✅  %-28s %s\n" "Ollama" ":11434  (v${_OV:-?})"
        else
            printf "    ❌  %-28s %s\n" "Ollama" "not running — $(_portal5_root launchctl-system com.portal5.ollama 'sudo launchctl kickstart -k system/com.portal5.ollama')"
        fi

        # oMLX inference server — serves the omlx-* backend groups
        if launchctl print "gui/$(id -u)/com.portal5.omlx" &>/dev/null 2>&1; then
            _OMK="${OMLX_API_KEY:-$(grep -m1 '^OMLX_API_KEY=' "${PORTAL_ROOT:-.}/.env" 2>/dev/null | cut -d= -f2-)}"
            if curl -sf -m 3 ${_OMK:+-H "Authorization: Bearer $_OMK"} -o /dev/null http://127.0.0.1:8085/v1/models 2>/dev/null; then
                _OMV="$("$(_omlx_venv_path)/bin/python" -c "import importlib.metadata as m; print(m.version('omlx'))" 2>/dev/null || true)"
                printf "    ✅  %-28s %s\n" "oMLX" ":8085  (v${_OMV:-?})"
            else
                printf "    ❌  %-28s %s\n" "oMLX" "wedged/not answering — launchctl kickstart -k gui/$(id -u)/com.portal5.omlx"
            fi
        fi

        if python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:${MFLUX_MCP_PORT:-8933}/health', timeout=2)" &>/dev/null 2>&1; then
            printf "    ✅  %-28s %s\n" "MFLUX image MCP" ":${MFLUX_MCP_PORT:-8933}"
        elif [ -f "$HOME/.portal5/mflux/.venv/bin/python" ]; then
            printf "    ❌  %-28s %s\n" "MFLUX image MCP" "installed but not running"
        else
            printf "    ℹ️   %-28s %s\n" "MFLUX image MCP" "not installed — ./launch.sh install-mflux"
        fi
        if python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:${VIDEO_MLX_MCP_PORT:-8935}/health', timeout=2)" &>/dev/null 2>&1; then
            printf "    ✅  %-28s %s\n" "video-mlx MCP" ":${VIDEO_MLX_MCP_PORT:-8935}"
        elif [ -f "$HOME/.portal5/video-mlx/ltx-2-mlx/.venv/bin/python" ]; then
            printf "    ❌  %-28s %s\n" "video-mlx MCP" "installed but not running"
        else
            printf "    ℹ️   %-28s %s\n" "video-mlx MCP" "not installed (video module off by default) — ./launch.sh install-video-mlx"
        fi

        if python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:${MUSIC_MCP_PORT:-8912}/health', timeout=2)" &>/dev/null 2>&1; then
            printf "    ✅  %-28s %s\n" "Music MCP" ":${MUSIC_MCP_PORT:-8912}"
        elif [ -x "$HOME/.portal5/music/ACE-Step-1.5/.venv/bin/python" ]; then
            printf "    ❌  %-28s %s\n" "Music MCP" "installed but not running"
        else
            printf "    ℹ️   %-28s %s\n" "Music MCP" "not installed — ./launch.sh install-music"
        fi

        # MLX Speech
        if python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:8918/health', timeout=2)" &>/dev/null 2>&1; then
            printf "    ✅  %-28s %s\n" "MLX Speech" ":8918 (Qwen3-TTS + Qwen3-ASR)"
        elif [ -f /tmp/portal-mlx-speech.pid ] && kill -0 "$(cat /tmp/portal-mlx-speech.pid)" 2>/dev/null; then
            printf "    ⏳  %-28s %s\n" "MLX Speech" "starting"
        elif python3 -c "import mlx_audio" &>/dev/null 2>&1; then
            printf "    ❌  %-28s %s\n" "MLX Speech" "installed but not running — ./launch.sh start-speech"
        fi

        # MLX Transcribe service status
        if python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:${MLX_TRANSCRIBE_PORT:-8924}/health', timeout=2)" &>/dev/null 2>&1; then
            printf "    ✅  %-28s %s\n" "MLX Transcribe" ":${MLX_TRANSCRIBE_PORT:-8924}"
        elif launchctl print "gui/$(id -u)/com.portal5.mlx-transcribe" &>/dev/null 2>&1; then
            printf "    ⏳  %-28s %s\n" "MLX Transcribe" "starting (launchd-managed)"
        elif [ -f /tmp/portal-mlx-transcribe.pid ] && kill -0 "$(cat /tmp/portal-mlx-transcribe.pid)" 2>/dev/null; then
            printf "    ⏳  %-28s %s\n" "MLX Transcribe" "starting (PID $(cat /tmp/portal-mlx-transcribe.pid))"
        elif [ -f scripts/mlx-transcribe.py ]; then
            printf "    ❌  %-28s %s\n" "MLX Transcribe" "installed but not running — ./launch.sh start-transcribe"
        fi

        # EmbeddingGemma 2 embedder (the platform's only embedder)
        if python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:${EG2_PORT:-8946}/health', timeout=2)" &>/dev/null 2>&1; then
            printf "    ✅  %-28s %s\n" "Embedding (EG2)" ":${EG2_PORT:-8946}"
        elif launchctl list com.portal5.eg2-embedding 2>/dev/null | grep -q '"PID"'; then
            printf "    ⏳  %-28s %s\n" "Embedding (EG2)" "starting (launchd-managed)"
        else
            printf "    ❌  %-28s %s\n" "Embedding (EG2)" "not running — ./launch.sh up"
        fi

        # Powermetrics daemon
        if [ -S /tmp/portal5-powermetrics.sock ] && python3 -c "import socket; s=socket.socket(socket.AF_UNIX); s.connect('/tmp/portal5-powermetrics.sock'); s.close()" &>/dev/null 2>&1; then
            printf "    ✅  %-28s %s\n" "Powermetrics" "/tmp/portal5-powermetrics.sock"
        elif launchctl list com.portal5.powermetrics 2>/dev/null | grep -q '"PID"'; then
            printf "    ⏳  %-28s %s\n" "Powermetrics" "starting (launchd)"
        else
            printf "    ❌  %-28s %s\n" "Powermetrics" "not running — $(_portal5_root install-powermetrics 'sudo ./launch.sh install-powermetrics')"
        fi

        # Host ML footprint watchdog (always-on services-only ceilings)
        if launchctl print "gui/$(id -u)/com.portal5.host-ml-watch" &>/dev/null 2>&1; then
            printf "    ✅  %-28s %s\n" "Host ML watchdog" "launchd, 30s footprint ceilings"
        else
            printf "    ❌  %-28s %s\n" "Host ML watchdog" "not loaded — ./launch.sh up"
        fi

        # oMLX watchdog (keeps :8085 alive across host-boot / restarts)
        if launchctl print "gui/$(id -u)/com.portal5.omlx-watchdog" &>/dev/null 2>&1; then
            printf "    ✅  %-28s %s\n" "oMLX watchdog" "launchd, 120s interval"
        else
            printf "    ❌  %-28s %s\n" "oMLX watchdog" "not loaded — ./launch.sh up"
        fi

        echo ""
    fi

    # ── Pipeline summary ──────────────────────────────────────────────────────
    echo "  PIPELINE"
    _PH=$(python3 -c "
import urllib.request, json
d = json.loads(urllib.request.urlopen('http://localhost:9099/health', timeout=3).read())
print(f\"{d.get('backends_healthy','?')}/{d.get('backends_total','?')} backends healthy, {d.get('workspaces','?')} workspaces\")
" 2>/dev/null)
    if [ -n "$_PH" ]; then
        printf "    ✅  %s\n" "$_PH"
    else
        printf "    ❌  Pipeline unreachable\n"
    fi
    echo ""

    # ── Model counts ─────────────────────────────────────────────────────────
    echo "  MODELS"
    local _OW_EMAIL="${OPENWEBUI_ADMIN_EMAIL:-admin@portal.local}"
    local _OW_PASS="${OPENWEBUI_ADMIN_PASSWORD:-}"
    _OW_COUNTS=$(python3 -c "
import httpx
try:
    # Workspace count from pipeline
    ws_count = '?'
    try:
        pr = httpx.get('http://localhost:9099/health', timeout=3)
        ws_count = str(pr.json().get('workspaces', '?'))
    except: pass
    # Persona count from OWUI
    ps_count = '?'
    r = httpx.post('http://localhost:8080/api/v1/auths/signin',
        json={'email': '${_OW_EMAIL}', 'password': '${_OW_PASS}'}, timeout=5)
    token = r.json().get('token','')
    if token:
        r2 = httpx.get('http://localhost:8080/api/v1/models/export',
            headers={'Authorization': 'Bearer ' + token}, timeout=5)
        items = r2.json() if isinstance(r2.json(), list) else r2.json().get('items', r2.json().get('data', []))
        ps_count = str(len(items))
    print(ws_count, ps_count)
except Exception as e:
    print('? ?')
" 2>/dev/null || echo "? ?")
    read -r _WS_COUNT _PERSONA_COUNT <<< "$_OW_COUNTS"
    if [ "$_WS_COUNT" != "?" ]; then
        printf "    ✅  Workspaces: %-4s  Personas: %s\n" "${_WS_COUNT}" "${_PERSONA_COUNT}"
    else
        printf "    ❌  Open WebUI not reachable (model counts unavailable)\n"
    fi
    echo ""

    # ── Channels (only shown when tokens are configured) ─────────────────────
    if [ -n "${TELEGRAM_BOT_TOKEN:-}" ] || [ -n "${SLACK_BOT_TOKEN:-}" ]; then
        echo "  CHANNELS"
        if [ -n "${TELEGRAM_BOT_TOKEN:-}" ]; then
            _TG=$(docker ps --format "{{.Names}}" 2>/dev/null | grep -c "portal5-telegram")
            if [ "$_TG" -ge 1 ]; then
                printf "    ✅  %-28s %s\n" "Telegram Bot" "running"
            else
                printf "    ❌  %-28s %s\n" "Telegram Bot" "configured but not running — ./launch.sh up"
            fi
        fi
        if [ -n "${SLACK_BOT_TOKEN:-}" ] && [ -n "${SLACK_APP_TOKEN:-}" ]; then
            _SL=$(docker ps --format "{{.Names}}" 2>/dev/null | grep -c "portal5-slack")
            if [ "$_SL" -ge 1 ]; then
                printf "    ✅  %-28s %s\n" "Slack Bot" "running"
            else
                printf "    ❌  %-28s %s\n" "Slack Bot" "configured but not running — ./launch.sh up"
            fi
        fi
        echo ""
    fi

}

# Propagate LOG_LEVEL and PORTAL_DEBUG_LOGS to every Portal-built container.
_PORTAL_LOGGING_OVERRIDE=""
_cleanup_compose_logging_override() {
    [ -n "${_PORTAL_LOGGING_OVERRIDE:-}" ] && rm -f "$_PORTAL_LOGGING_OVERRIDE"
}
_setup_compose_logging_override() {
    local py="$PORTAL_ROOT/.venv/bin/python"
    [ -x "$py" ] || py="$(command -v python3 || true)"
    [ -n "$py" ] || return 0
    local base_compose="$COMPOSE_DIR/docker-compose.yml"
    [ -f "$base_compose" ] || return 0
    local tmp
    tmp="$(mktemp "${TMPDIR:-/tmp}/portal5-logging-override.XXXXXX")" || return 0
    local yml="${tmp}.yml"
    mv "$tmp" "$yml"
    if "$py" - "$base_compose" "$yml" <<'PY' 2>/dev/null; then
import sys, yaml
src, dst = sys.argv[1], sys.argv[2]
doc = yaml.safe_load(open(src, encoding="utf-8")) or {}
services = doc.get("services") or {}
override = {
    name: {
        "environment": [
            "LOG_LEVEL=${LOG_LEVEL:-INFO}",
            "PORTAL_DEBUG_LOGS=${PORTAL_DEBUG_LOGS:-false}",
        ]
    }
    for name, spec in services.items()
    if isinstance(spec, dict) and "build" in spec and name not in ("open-webui", "dind")
}
if not override:
    sys.exit(1)
with open(dst, "w", encoding="utf-8") as fh:
    yaml.safe_dump({"services": override}, fh)
PY
        _PORTAL_LOGGING_OVERRIDE="$yml"
        trap _cleanup_compose_logging_override EXIT
        if [ -z "${COMPOSE_FILE:-}" ]; then
            export COMPOSE_FILE="${base_compose}:${_PORTAL_LOGGING_OVERRIDE}"
        fi
    else
        rm -f "$yml"
    fi
}
