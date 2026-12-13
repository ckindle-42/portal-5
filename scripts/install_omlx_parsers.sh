#!/bin/zsh
# Install repo-maintained oMLX tool parsers into ~/omlx-live/venv and stamp models.
#
# Usage: scripts/install_omlx_parsers.sh
set -euo pipefail

REPO_ROOT="${0:a:h:h}"
PARSER_SRC="$REPO_ROOT/scripts/omlx/deepseek_r1_tool_parser.py"
MODEL_DIR="/Volumes/data01/omlx-models/DeepSeek-R1-0528-Qwen3-8B-4bit"

OMLX_VENV_PATH="${OMLX_VENV_PATH:-$HOME/omlx-live/venv}"
if [[ ! -x "$OMLX_VENV_PATH/bin/python" ]]; then
  echo "ERROR: oMLX venv python not found at $OMLX_VENV_PATH — is omlx installed?" >&2
  exit 1
fi
TARGET_DIR=$("$OMLX_VENV_PATH/bin/python" -c 'import site; from pathlib import Path; print(next((str(Path(p) / "mlx_lm" / "tool_parsers") for p in site.getsitepackages() if (Path(p) / "mlx_lm" / "tool_parsers").is_dir()), ""))')
if [[ -z "$TARGET_DIR" ]]; then
  echo "ERROR: no mlx_lm/tool_parsers dir under $OMLX_VENV_PATH — is omlx installed?" >&2
  exit 1
fi

cp "$PARSER_SRC" "$TARGET_DIR/deepseek_r1.py"
echo "installed: $TARGET_DIR/deepseek_r1.py"

"$REPO_ROOT/.venv/bin/python3" - "$MODEL_DIR" <<'EOF'
import json, sys, pathlib
cfg_path = pathlib.Path(sys.argv[1]) / "tokenizer_config.json"
cfg = json.loads(cfg_path.read_text())
if cfg.get("tool_parser_type") != "deepseek_r1":
    cfg["tool_parser_type"] = "deepseek_r1"
    cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
    print(f"stamped: {cfg_path} tool_parser_type=deepseek_r1")
else:
    print(f"already stamped: {cfg_path}")
EOF

echo "restart oMLX to pick up the parser: launchctl kickstart -k gui/$(id -u)/com.portal5.omlx"
