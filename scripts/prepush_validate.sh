#!/usr/bin/env bash
# Pre-push: system validation and doc-truth as a REPORT — prints findings, never blocks.
set -uo pipefail
# A git hook inherits the caller's PATH; a GUI git client's omits ~/.local/bin, where uv
# lives, so a bare `uv` here makes the whole report vanish behind "uv: command not found".
UV="${UV_BIN:-${HOME}/.local/bin/uv}"
[ -x "$UV" ] || UV="$(command -v uv 2>/dev/null || true)"
if [ -z "$UV" ]; then
  echo "pre-push: uv not found — validation report skipped, push not blocked" >&2
  exit 0
fi
env PORTAL5_VALIDATE_CHANGED_ONLY=1 "$UV" run python3 scripts/validate_system.py --skip-pytest \
  || echo "pre-push: validate_system did not finish cleanly — report only, push not blocked" >&2
"$UV" run portal docs check \
  || echo "pre-push: portal docs check reported findings — report only, push not blocked" >&2
exit 0
