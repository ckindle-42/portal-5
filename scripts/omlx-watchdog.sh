#!/usr/bin/env bash
# omlx-watchdog.sh — liveness watchdog for the host-native oMLX server (:8085).
#
# Why this exists: oMLX is supervised by com.portal5.omlx, whose KeepAlive only restarts on exit.
# oMLX has been observed to wedge instead — the process stays alive but stops
# answering on :8085 (RSS collapses, the OpenAI surface times out). launchd
# never notices, and every `omlx-*` backend group in config/backends.yaml then
# reports unhealthy until restarted via launchctl. Probes :8085 and restarts after 2 fails.
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HEALTH_URL="${OMLX_HEALTH_URL:-http://127.0.0.1:8085/v1/models}"
# launchd gives this script no .env; read the oMLX key from it when not exported.
OMLX_API_KEY="${OMLX_API_KEY:-$(grep -m1 '^OMLX_API_KEY=' "$REPO_ROOT/.env" 2>/dev/null | cut -d= -f2-)}"
OMLX_VENV_PATH="${OMLX_VENV_PATH:-$(grep -m1 '^OMLX_VENV_PATH=' "$REPO_ROOT/.env" 2>/dev/null | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//')}"
OMLX_VENV_PATH="${OMLX_VENV_PATH:-${HOME}/omlx-live/venv}"
OMLX_SERVICE_LABEL="com.portal5.omlx"
STATE_FILE="${OMLX_WATCHDOG_STATE:-${TMPDIR:-/tmp}/portal5-omlx-watchdog.state}"
LOG_DIR="${HOME}/.portal5/logs"
LOG_FILE="${LOG_DIR}/omlx-watchdog.log"
FAIL_THRESHOLD=2
PROBE_TIMEOUT=8
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$REPO_ROOT/.venv/bin/python3"

export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH}"
mkdir -p "$LOG_DIR"

_restart_service() {
    launchctl kickstart -k "gui/$(id -u)/${OMLX_SERVICE_LABEL}"
}

_log() { printf '%s  %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$*" >> "$LOG_FILE"; }

# --- DeepSeek-R1 oMLX tool-parser self-check (P5-FANOUT-001 follow-up) ---
# scripts/install_omlx_parsers.sh installs deepseek_r1_tool_parser.py and stamps tokenizer_config.
PARSER_SRC="${REPO_ROOT}/scripts/omlx/deepseek_r1_tool_parser.py"
MODEL_DIR="/Volumes/data01/omlx-models/DeepSeek-R1-0528-Qwen3-8B-4bit"
PARSER_STATE_FILE="${OMLX_WATCHDOG_PARSER_STATE:-${TMPDIR:-/tmp}/portal5-omlx-parser-watchdog.state}"

_check_deepseek_parser() {
    local target_dir stamped
    if [[ ! -x "${OMLX_VENV_PATH}/bin/python" ]]; then
        _log "PARSER CHECK: oMLX venv python missing at ${OMLX_VENV_PATH} — skipping"
        return 0
    fi
    target_dir="$("${OMLX_VENV_PATH}/bin/python" -c 'import site; from pathlib import Path; print(next((str(Path(p) / "mlx_lm" / "tool_parsers") for p in site.getsitepackages() if (Path(p) / "mlx_lm" / "tool_parsers").is_dir()), ""))' 2>/dev/null)"
    if [ -z "$target_dir" ]; then
        _log "PARSER CHECK: no mlx_lm/tool_parsers dir found under ${OMLX_VENV_PATH} — skipping (oMLX layout may have changed)"
        return 0
    fi
    if [ ! -f "$target_dir/deepseek_r1.py" ] || ! cmp -s "$PARSER_SRC" "$target_dir/deepseek_r1.py"; then
        _log "PARSER CHECK FAILED: deepseek_r1.py missing or stale in ${target_dir}"
        return 1
    fi
    if [ ! -f "${MODEL_DIR}/tokenizer_config.json" ]; then
        _log "PARSER CHECK: model dir ${MODEL_DIR} not found — skipping stamp check"
        return 0
    fi
    stamped="$("$PY" -c "import json; print(json.load(open('${MODEL_DIR}/tokenizer_config.json')).get('tool_parser_type',''))" 2>/dev/null || true)"
    if [ "$stamped" != "deepseek_r1" ]; then
        _log "PARSER CHECK FAILED: tokenizer_config.json tool_parser_type='${stamped}' (expected deepseek_r1)"
        return 1
    fi
    return 0
}

_run_parser_check() {
    if _check_deepseek_parser; then
        if [ -f "$PARSER_STATE_FILE" ] && [ "$(cat "$PARSER_STATE_FILE" 2>/dev/null || echo 0)" != "0" ]; then
            _log "PARSER CHECK: recovered"
        fi
        echo 0 > "$PARSER_STATE_FILE"
        return
    fi
    parser_fails="$(cat "$PARSER_STATE_FILE" 2>/dev/null || echo 0)"
    case "$parser_fails" in ''|*[!0-9]*) parser_fails=0 ;; esac
    parser_fails=$((parser_fails + 1))
    echo "$parser_fails" > "$PARSER_STATE_FILE"
    if [ "$parser_fails" -eq 1 ]; then
        _log "PARSER CHECK: reinstalling via install_omlx_parsers.sh"
        if "${REPO_ROOT}/scripts/install_omlx_parsers.sh" >> "$LOG_FILE" 2>&1; then
            _log "PARSER CHECK: reinstalled — restarting oMLX to load it"
            _restart_service >> "$LOG_FILE" 2>&1 \
                && _log "restart issued OK (parser reinstall)" \
                || _log "restart FAILED after parser reinstall — manual intervention needed"
        else
            _log "PARSER CHECK: install_omlx_parsers.sh FAILED — manual intervention needed"
        fi
    else
        _log "PARSER CHECK: still failing after reinstall attempt (${parser_fails} consecutive checks) — needs a human, not retrying again"
    fi
}

code="$(curl -fsS -o /dev/null -m "$PROBE_TIMEOUT" ${OMLX_API_KEY:+-H "Authorization: Bearer $OMLX_API_KEY"} -w '%{http_code}' "$HEALTH_URL" 2>/dev/null || true)"

if [ "$code" = "200" ]; then
    if [ -f "$STATE_FILE" ] && [ "$(cat "$STATE_FILE" 2>/dev/null || echo 0)" != "0" ]; then
        _log "recovered — oMLX answering 200 on ${HEALTH_URL}"
    fi
    echo 0 > "$STATE_FILE"
    _run_parser_check
    exit 0
fi

fails="$(cat "$STATE_FILE" 2>/dev/null || echo 0)"
case "$fails" in ''|*[!0-9]*) fails=0 ;; esac
fails=$((fails + 1))
echo "$fails" > "$STATE_FILE"
_log "probe failed (http_code='${code:-000}') — consecutive failures: ${fails}/${FAIL_THRESHOLD}"

if [ "$fails" -ge "$FAIL_THRESHOLD" ]; then
    _log "restarting service '${OMLX_SERVICE_LABEL}'"
    if _restart_service >> "$LOG_FILE" 2>&1; then
        _log "restart issued OK"
    else
        _log "restart FAILED — check 'launchctl print gui/$(id -u)/${OMLX_SERVICE_LABEL}' and /opt/homebrew/var/log/omlx.log"
    fi
    echo 0 > "$STATE_FILE"
fi

exit 0
