#!/usr/bin/env bash
set -euo pipefail
JOB_DIR="${JOB_DIR:-.}"
[ -f "$JOB_DIR/03_model.md" ] || { echo "FAIL: 03_model.md missing"; exit 1; }
payload="$JOB_DIR/artifacts/payload.bin"
[ -f "$payload" ] || { echo "FAIL: artifacts/payload.bin missing"; exit 1; }
expected=$(sha256sum "$payload")
expected=${expected%% *}
if grep -qF "$expected" "$JOB_DIR/03_model.md"; then echo "PASS: hash"; exit 0; else echo "FAIL: hash"; exit 1; fi
