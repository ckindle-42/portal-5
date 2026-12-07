#!/usr/bin/env bash
# Pre-push: system validation and doc-truth as a REPORT — prints findings, never blocks.
set -uo pipefail
env PORTAL5_VALIDATE_CHANGED_ONLY=1 uv run python3 scripts/validate_system.py --skip-pytest \
  || echo "pre-push: validate_system did not finish cleanly — report only, push not blocked" >&2
uv run portal docs check \
  || echo "pre-push: portal docs check reported findings — report only, push not blocked" >&2
exit 0
