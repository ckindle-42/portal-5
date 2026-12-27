"""Host energy split by workspace, from exact request intervals.

Requests run in any pipeline worker, while one worker reads the power daemon. Each worker
keeps its request intervals in a small file; the reader overlaps them with each power
sample's own time window. Energy is the whole host's draw while a workspace's requests run,
split by running time when requests overlap. Energy with no request running stays unassigned.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Iterable
from pathlib import Path

from portal.platform.inference import load_guard

logger = logging.getLogger(__name__)

Interval = tuple[str, float, float]

#: Longer than the daemon's sample history, so a late read still finds its requests.
_KEEP_S = 300.0

_dir: Path | None = None
_active: dict[int, tuple[str, float]] = {}
_done: list[Interval] = []


def enable() -> None:
    """Start recording in this worker; drops a file left by a previous holder of this pid."""
    global _dir
    _dir = load_guard._PROCESS_LOCK_DIR / "request-intervals"
    _active.clear()
    _done.clear()
    _write()


def _write() -> None:
    if _dir is None:
        return
    try:
        _dir.mkdir(parents=True, exist_ok=True)
        path = _dir / f"{os.getpid()}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"active": list(_active.values()), "done": _done}))
        tmp.replace(path)
    except OSError as e:
        logger.warning("request intervals not saved; workspace energy will read low: %s", e)


def begin(key: int, workspace: str) -> None:
    """A request started running."""
    if _dir is None:
        return
    _active[key] = (workspace, time.time())
    _write()


def end(key: int) -> None:
    """A request finished. Unknown keys are ignored."""
    started = _active.pop(key, None)
    if started is None:
        return
    now = time.time()
    _done[:] = [item for item in _done if item[2] > now - _KEEP_S]
    _done.append((started[0], started[1], now))
    _write()


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def intervals() -> list[Interval]:
    """Every worker's request intervals; a running request extends to now."""
    if _dir is None:
        return []
    now = time.time()
    found: list[Interval] = []
    for path in _dir.glob("*.json"):
        try:
            record = json.loads(path.read_text())
            alive = _alive(int(path.stem))
        except (OSError, ValueError):
            continue
        found += [(ws, start, stop) for ws, start, stop in record["done"]]
        if alive:
            found += [(ws, start, now) for ws, start in record["active"]]
    return found


def split(
    requests: Iterable[Interval], start: float, stop: float, joules: float, idle_w: float | None
) -> dict[str, float]:
    """Share one power sample's energy among the workspaces that ran during it.

    A sample is one average over its window. When requests cover only part of it, the idle
    draw is charged to the uncovered part and the rest to the requests, never less than
    their proportional share.
    """
    clipped = [(ws, max(a, start), min(b, stop)) for ws, a, b in requests if a < stop and b > start]
    seconds = stop - start
    if not clipped or seconds <= 0:
        return {}
    covered, reach = 0.0, start
    for _, a, b in sorted(clipped, key=lambda item: item[1]):
        covered += max(0.0, b - max(a, reach))
        reach = max(reach, b)
    busy = joules * covered / seconds
    if idle_w is not None:
        busy = min(joules, max(busy, joules - idle_w * (seconds - covered)))
    total = sum(b - a for _, a, b in clipped)
    shares: dict[str, float] = {}
    if total > 0:
        for ws, a, b in clipped:
            shares[ws] = shares.get(ws, 0.0) + busy * (b - a) / total
    return shares
