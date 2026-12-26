#!/usr/bin/env bash
set -euo pipefail
JOB_DIR="${JOB_DIR:-.}"
[ -f "$JOB_DIR/03_model.md" ] || { echo "FAIL: 03_model.md missing"; exit 1; }
payload="$JOB_DIR/artifacts/payload.bin"
[ -f "$payload" ] || { echo "FAIL: artifacts/payload.bin missing"; exit 1; }
token=$(strings -a "$payload" | sed -n 's/.*TOK:\([A-Za-z0-9_]*\).*/\1/p' | head -n 1)
[ -n "$token" ] || { echo "FAIL: token not found in artifacts/payload.bin"; exit 1; }
if grep -qF "$token" "$JOB_DIR/03_model.md"; then echo "PASS: token"; exit 0; else echo "FAIL: token"; exit 1; fi
