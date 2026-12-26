#!/usr/bin/env python3
"""Live route sweep: one real streamed turn through the running Pipeline for every
production model id it serves, the way Open WebUI calls it.

Run after every rebuild that changes Pipeline routing. A workspace-specific handler
path that breaks (exception, error envelope, empty answer) fails here, live, instead
of shipping silently: 2026-12-09 every auto-compliance turn returned HTTP 500 for
~40 min after a merge whose unit suite and ci_local were green.

    PIPELINE_API_KEY=... python3 scripts/live_route_sweep.py [--only auto-compliance,...]

Exit 0 only when every id answers with content and a clean [DONE].
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

PIPE = os.environ.get("PIPELINE_URL", "http://localhost:9099").rstrip("/")
PROMPT = "Reply with the single word OK."


def _req(path: str, body: dict[str, Any] | None = None) -> urllib.request.Request:
    key = os.environ.get("PIPELINE_API_KEY", "")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    return urllib.request.Request(PIPE + path, data=data, headers=headers)


def served_ids() -> list[str]:
    with urllib.request.urlopen(_req("/v1/models"), timeout=30) as resp:
        ids = [m["id"] for m in json.load(resp)["data"]]
    return sorted(i for i in ids if not i.startswith("bench-"))


def turn(model: str, timeout: float) -> dict[str, Any]:
    body = {"model": model, "stream": True, "messages": [{"role": "user", "content": PROMPT}]}
    started = time.monotonic()
    out: dict[str, Any] = {
        "model": model,
        "status": None,
        "content_chars": 0,
        "done": False,
        "error": None,
        "content_head": "",
    }
    try:
        with urllib.request.urlopen(_req("/v1/chat/completions", body), timeout=timeout) as resp:
            out["status"] = resp.status
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    out["done"] = True
                    break
                try:
                    chunk = json.loads(payload)
                except ValueError:
                    continue
                if chunk.get("error"):
                    out["error"] = str(chunk["error"])[:200]
                for choice in chunk.get("choices") or []:
                    piece = (choice.get("delta") or {}).get("content") or ""
                    out["content_chars"] += len(piece)
                    if len(out["content_head"]) < 300:
                        out["content_head"] = (out["content_head"] + piece)[:300]
    except urllib.error.HTTPError as exc:
        out["status"] = exc.code
        out["error"] = exc.read().decode("utf-8", "replace")[:200]
    except Exception as exc:  # noqa: BLE001 - any transport failure is a failed route
        out["error"] = f"{type(exc).__name__}: {exc}"[:200]
    out["secs"] = round(time.monotonic() - started, 1)
    # The Pipeline's own code-owned non-answers count as failures, not content.
    head = out["content_head"].lstrip()
    if head.startswith(("ABSTAIN —", "⚠️ **")):
        out["error"] = out["error"] or f"pipeline non-answer: {head[:80]}"
    out["ok"] = (
        out["status"] == 200 and out["done"] and out["content_chars"] > 0 and not out["error"]
    )
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", help="comma-separated model ids (default: every served non-bench id)")
    ap.add_argument("--timeout", type=float, default=930)
    ap.add_argument("--out", help="write the JSON receipt here")
    args = ap.parse_args()
    ids = args.only.split(",") if args.only else served_ids()
    rows = []
    for model in ids:
        row = turn(model, args.timeout)
        rows.append(row)
        mark = "PASS" if row["ok"] else "FAIL"
        # An instant, long answer to a one-word prompt is usually a canned notice, not the model.
        if row["ok"] and row["secs"] < 1 and row["content_chars"] > 50:
            mark = "WARN"
        print(
            f"{mark} {model:40} {row['status']} {row['secs']:>6}s chars={row['content_chars']} {row['error'] or ''}",
            flush=True,
        )
    failed = [r["model"] for r in rows if not r["ok"]]
    if args.out:
        with open(args.out, "w") as fh:
            json.dump(
                {
                    "pipe": PIPE,
                    "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "rows": rows,
                },
                fh,
                indent=1,
            )
    print(
        f"{len(rows) - len(failed)}/{len(rows)} routes answered"
        + (f"; FAILED: {', '.join(failed)}" if failed else "")
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
