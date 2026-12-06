#!/usr/bin/env bash
# coding_task/ is local-only: allow only untrack deletions; fail if any path under it is tracked.
set -euo pipefail

staged=$(git diff --cached --name-status -- coding_task/ 2>/dev/null || true)
if [ -n "$staged" ]; then
  # Allow only pure deletions (D / D<score> from git rm --cached).
  bad=$(printf '%s\n' "$staged" | grep -v $'^D[0-9]*	' || true)
  if [ -n "$bad" ]; then
    echo "coding_task/ is local-only; only deletions (untrack) may be staged:" >&2
    printf '%s\n' "$bad" >&2
    exit 1
  fi
fi

tracked=$(git ls-files -- coding_task/ 2>/dev/null || true)
if [ -n "$tracked" ]; then
  echo "coding_task/ paths are tracked but must not be:" >&2
  printf '%s\n' "$tracked" >&2
  exit 1
fi
