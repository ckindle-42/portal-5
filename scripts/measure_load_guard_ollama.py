#!/usr/bin/env python3
"""Measure Pipeline load-guard, Ollama, runner, and macOS memory during an unload."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

GIB = 1024**3
PIPELINE_URL = os.environ.get("PIPELINE_URL", "http://localhost:9099").rstrip("/")


def _request(
    url: str,
    key: str,
    path: str,
    body: dict[str, Any] | None = None,
    timeout: float = 30.0,
    method: str | None = None,
) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode()
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    request = urllib.request.Request(url + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"{method or 'GET'} {path}: HTTP {exc.code}: {detail}") from exc


def _ps_rows(url: str, key: str) -> list[dict[str, Any]]:
    _, payload = _request(url, key, "/ollama/api/ps")
    return payload.get("models") or []


def _target_row(rows: list[dict[str, Any]], model: str) -> dict[str, Any] | None:
    return next(
        (
            row
            for row in rows
            if str(row.get("name") or row.get("model") or "").casefold() == model.casefold()
        ),
        None,
    )


def _guard_view(url: str, key: str, model: str) -> dict[str, Any]:
    _, report = _request(url, key, "/admin/seat-fit", method="POST")
    residents = report.get("ollama_residents") or {}
    target = next(
        (value for name, value in residents.items() if str(name).casefold() == model.casefold()),
        None,
    )
    return {
        "ceiling": report.get("ceiling_gib"),
        "headroom": report.get("headroom_gib"),
        "idle": report.get("idle_ollama_gib"),
        "available": report.get("available_gib"),
        "target": None if target is None else target.get("gib"),
    }


def _runner_rss() -> dict[str, int]:
    result = subprocess.run(
        ["ps", "-axo", "pid=,rss=,command="], capture_output=True, text=True, check=False
    )
    if result.returncode:
        return {}
    found: dict[str, int] = {}
    for line in result.stdout.splitlines():
        fields = line.strip().split(maxsplit=2)
        if len(fields) != 3 or not re.search(r"ollama runner|llama-server", fields[2], re.I):
            continue
        try:
            found[fields[0]] = int(fields[1]) * 1024
        except ValueError:
            continue
    return found


def _vm_stats() -> dict[str, float]:
    result = subprocess.run(["vm_stat"], capture_output=True, text=True, check=False)
    if result.returncode:
        return {}
    page = re.search(r"page size of (\d+) bytes", result.stdout)
    if page is None:
        return {}
    page_bytes = int(page.group(1))
    pages: dict[str, int] = {}
    for line in result.stdout.splitlines():
        match = re.match(r"Pages (free|inactive|purgeable|speculative):\s*(\d+)", line)
        if match:
            pages[match.group(1)] = int(match.group(2))
    return {name: count * page_bytes / GIB for name, count in pages.items()}


def _gib(value: Any) -> str:
    try:
        return f"{float(value) / GIB:.2f}"
    except (TypeError, ValueError):
        return "—"


def _display(value: Any) -> str:
    return "—" if value is None else f"{float(value):.2f}"


def _snapshot(url: str, key: str, model: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    guard = _guard_view(url, key, model)
    resident = _target_row(_ps_rows(url, key), model)
    return guard, resident


def _print_row(
    elapsed: str,
    phase: str,
    guard: dict[str, Any],
    resident: dict[str, Any] | None,
    runners: dict[str, int],
    new_runner_pids: set[str],
    vm_stats: dict[str, float],
) -> None:
    runner_all = sum(runners.values())
    runner_new = sum(runners.get(pid, 0) for pid in new_runner_pids)
    print(
        f"{elapsed:>9} {phase:>8} {_display(guard['ceiling']):>9} "
        f"{_display(guard['headroom']):>10} {_display(guard['target']):>12} "
        f"{_display(guard['idle']):>10} {_display(guard['available']):>12} "
        f"{('yes' if resident else 'no'):>7} "
        f"{_gib(None if resident is None else resident.get('size')):>11} "
        f"{_gib(None if resident is None else resident.get('size_vram')):>13} "
        f"{_gib(runner_all):>14} {_gib(runner_new):>14} "
        f"{_display(vm_stats.get('free')):>10} {_display(vm_stats.get('inactive')):>12} "
        f"{_display(vm_stats.get('purgeable')):>13} {_display(vm_stats.get('speculative')):>15}"
    )


def _measure(model: str, timeout: float) -> int:
    if sys.platform != "darwin":
        raise RuntimeError("this measurement requires macOS (ps, vm_stat, and unified memory)")
    key = os.environ.get("PIPELINE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("PIPELINE_API_KEY is not set")
    url = PIPELINE_URL
    before_rows = _ps_rows(url, key)
    if _target_row(before_rows, model) is not None:
        raise RuntimeError(f"{model} is already resident; choose a cold Ollama model")
    before_pids = set(_runner_rss())
    print(f"model={model} pipeline={url}")
    print(
        f"preload_ollama_residents={len(before_rows)} runner_pids={','.join(sorted(before_pids)) or 'none'}"
    )
    print("runner RSS is ps resident memory; Ollama may use shared mappings.")

    status, loaded = _request(
        url,
        key,
        "/ollama/api/generate",
        {
            "model": model,
            "prompt": "Reply with one token: OK.",
            "stream": False,
            "keep_alive": "10m",
            "options": {"num_predict": 1},
        },
        timeout,
        "POST",
    )
    if status != 200 or (isinstance(loaded, dict) and loaded.get("error")):
        raise RuntimeError(f"Pipeline load failed: {loaded}")
    loaded_runners = _runner_rss()
    new_runner_pids = set(loaded_runners) - before_pids
    loaded_guard, loaded_resident = _snapshot(url, key, model)
    loaded_vm_stats = _vm_stats()
    print(f"load_http={status} new_runner_pids={','.join(sorted(new_runner_pids)) or 'none'}")

    status, unloaded = _request(
        url,
        key,
        "/ollama/api/generate",
        {"model": model, "prompt": "", "stream": False, "keep_alive": 0},
        timeout,
        "POST",
    )
    if status != 200 or (isinstance(unloaded, dict) and unloaded.get("error")):
        raise RuntimeError(f"Pipeline unload failed: {unloaded}")
    print(f"unload_http={status}")
    print(
        " elapsed_s    phase ceiling_gib guard_headroom_gib guard_model_gib "
        "idle_ollama_gib available_gib ps_resident ps_size_gib ps_size_vram_gib runner_rss_all_gib "
        "runner_rss_new_gib vm_free_gib vm_inactive_gib vm_purgeable_gib vm_speculative_gib"
    )
    _print_row(
        "loaded",
        "loaded",
        loaded_guard,
        loaded_resident,
        loaded_runners,
        new_runner_pids,
        loaded_vm_stats,
    )
    started = time.monotonic()
    for second in range(61):
        if second:
            time.sleep(max(0.0, started + second - time.monotonic()))
        guard, resident = _snapshot(url, key, model)
        runners = _runner_rss()
        _print_row(
            f"{time.monotonic() - started:7.1f}s",
            "after",
            guard,
            resident,
            runners,
            new_runner_pids,
            _vm_stats(),
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="cold Ollama GGUF model id")
    parser.add_argument("--timeout", type=float, default=930, help="Pipeline request timeout")
    args = parser.parse_args()
    try:
        return _measure(args.model, args.timeout)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
