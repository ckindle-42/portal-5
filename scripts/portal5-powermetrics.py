#!/usr/bin/env python3
"""Portal 5 powermetrics reader daemon.

Runs `powermetrics` continuously, parses the output, exposes current power
consumption (in watts) plus 1-min/10-min averages on a Unix domain socket and on
loopback TCP. Docker Desktop does not carry host Unix sockets into containers, so
the pipeline reads the TCP listener.

Install (root; the dispatcher is NOPASSWD in sudoers):
    sudo -n /usr/local/sbin/portal5-root install-powermetrics
"""

from __future__ import annotations

import collections
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from typing import Any

SOCKET_PATH = "/tmp/portal5-powermetrics.sock"
TCP_ADDR = ("127.0.0.1", 8945)
SAMPLE_INTERVAL_MS = 10000
MAX_BUFFER_LINES = 20000
SAMPLE_HISTORY = 12


class PowerSampler:
    def __init__(self) -> None:
        self.current_w = 0.0
        self.cpu_w = 0.0
        self.gpu_w = 0.0
        self.ane_w = 0.0
        self.dram_w = 0.0
        self.lock = threading.Lock()
        self.history_1min: collections.deque[float] = collections.deque(maxlen=6)
        self.history_10min: collections.deque[float] = collections.deque(maxlen=60)
        # [end epoch, seconds covered, average watts]: lets a reader add up energy exactly.
        self.samples: collections.deque[list[float]] = collections.deque(maxlen=SAMPLE_HISTORY)

    def update(self, sample: dict[str, Any]) -> None:
        with self.lock:
            self.cpu_w = sample.get("cpu_w", 0.0)
            self.gpu_w = sample.get("gpu_w", 0.0)
            self.ane_w = sample.get("ane_w", 0.0)
            self.dram_w = sample.get("dram_w", 0.0)
            total = self.cpu_w + self.gpu_w + self.ane_w + self.dram_w
            self.current_w = total
            self.history_1min.append(total)
            self.history_10min.append(total)
            seconds = sample.get("seconds", SAMPLE_INTERVAL_MS / 1000)
            self.samples.append([round(time.time(), 3), round(seconds, 3), round(total, 3)])

    def get_state(self) -> dict[str, Any]:
        with self.lock:
            return {
                "current_w": round(self.current_w, 2),
                "cpu_w": round(self.cpu_w, 2),
                "gpu_w": round(self.gpu_w, 2),
                "ane_w": round(self.ane_w, 2),
                "dram_w": round(self.dram_w, 2),
                "avg_1min_w": round(sum(self.history_1min) / max(len(self.history_1min), 1), 2),
                "avg_10min_w": round(sum(self.history_10min) / max(len(self.history_10min), 1), 2),
                "samples_1min": len(self.history_1min),
                "samples_10min": len(self.history_10min),
                "samples": list(self.samples),
                "ts": time.time(),
            }


def run_powermetrics(sampler: PowerSampler) -> None:
    while True:
        try:
            cmd = [
                "powermetrics",
                "--samplers",
                "cpu_power,gpu_power,ane_power",
                "-i",
                str(SAMPLE_INTERVAL_MS),
                "-f",
                "plist",
            ]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            assert proc.stdout is not None
            for doc in iter_plist_documents(iter(proc.stdout.readline, b"")):
                sample = parse_plist_buffer(doc)
                if sample:
                    sampler.update(sample)
            print("[powermetrics] subprocess exited; retrying in 5s", file=sys.stderr)
            time.sleep(5)
        except FileNotFoundError:
            print("[powermetrics] command not found — Apple Silicon required", file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            print(f"[powermetrics] error: {e}", file=sys.stderr)
            time.sleep(5)


def iter_plist_documents(lines: Iterator[bytes]) -> Iterator[str]:
    """Yield one plist document per powermetrics sample.

    Samples are split on the closing ``</plist>`` tag. The previous split on a
    line *starting* with ``<?xml`` never matched, because powermetrics puts a NUL
    byte between samples, so every line was buffered forever and no sample was
    parsed. The buffer is capped so a format change can never grow it without bound.
    """
    buf: list[str] = []
    for line in lines:
        line_str = line.decode(errors="replace").replace("\x00", "").strip()
        if not line_str:
            continue
        buf.append(line_str)
        if "</plist>" in line_str:
            yield "\n".join(buf)
            buf = []
        elif len(buf) > MAX_BUFFER_LINES:
            print("[powermetrics] no sample boundary found; dropping buffer", file=sys.stderr)
            buf = []


def parse_plist_buffer(text: str) -> dict[str, float] | None:
    try:
        sample: dict[str, float] = {}
        # `powermetrics -f plist` reports milliwatts as <real> (e.g. cpu_power
        # 6553.71). combined_power is the CPU+GPU+ANE total, so it is not read.
        for key, attr in [
            ("cpu_power", "cpu_w"),
            ("gpu_power", "gpu_w"),
            ("ane_power", "ane_w"),
            ("dram_power", "dram_w"),
        ]:
            m = re.search(
                rf"<key>{re.escape(key)}</key>\s*<(?:real|integer)>([\d.]+)</(?:real|integer)>",
                text,
            )
            if m:
                sample[attr] = float(m.group(1)) / 1000.0
        if not sample:
            return None
        elapsed = re.search(r"<key>elapsed_ns</key>\s*<integer>(\d+)</integer>", text)
        if elapsed:
            sample["seconds"] = int(elapsed.group(1)) / 1e9
        return sample
    except Exception:
        return None


def serve_socket(sampler: PowerSampler) -> None:
    if os.path.exists(SOCKET_PATH):
        os.unlink(SOCKET_PATH)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.bind(SOCKET_PATH)
    os.chmod(SOCKET_PATH, 0o666)
    sock.listen(8)
    print(f"[powermetrics] socket listening at {SOCKET_PATH}", file=sys.stderr)
    accept_loop(sock, sampler)


def serve_tcp(sampler: PowerSampler) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(TCP_ADDR)
    except OSError as e:
        print(f"[powermetrics] TCP {TCP_ADDR} unavailable: {e}", file=sys.stderr)
        return
    sock.listen(8)
    print(f"[powermetrics] listening on {TCP_ADDR[0]}:{TCP_ADDR[1]}", file=sys.stderr)
    accept_loop(sock, sampler)


def accept_loop(sock: socket.socket, sampler: PowerSampler) -> None:
    while True:
        try:
            conn, _ = sock.accept()
            try:
                state = sampler.get_state()
                conn.sendall((json.dumps(state) + "\n").encode())
            finally:
                conn.close()
        except Exception as e:
            print(f"[socket] error: {e}", file=sys.stderr)


def main() -> None:
    sampler = PowerSampler()
    t = threading.Thread(target=run_powermetrics, args=(sampler,), daemon=True)
    t.start()
    time.sleep(12)
    threading.Thread(target=serve_tcp, args=(sampler,), daemon=True).start()
    serve_socket(sampler)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    main()
