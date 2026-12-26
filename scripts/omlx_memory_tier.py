#!/usr/bin/env python3
"""Set oMLX's memory guard tier in ~/.omlx/settings.json; restart oMLX only on change.

Daily operation (Portal stack + Ollama up) runs `balanced`. `aggressive` (1.5GB
reserve vs 5.1GB) was added 2026-10-01 for the removed REAP-288 IDE session:
with the stack down `balanced` left a ~39.8GB prefill ceiling that rejected its
~39.97GB peak even for a one-word prompt. Nothing sets it since the removal
(2026-10-21); `./launch.sh up` always puts `balanced` back.

Usage: omlx_memory_tier.py {safe|balanced|aggressive|custom} [--ceiling-gb N] [--settings PATH] [--no-restart]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.omlx_venv_install import omlx_restart_command  # noqa: E402

SETTINGS = Path.home() / ".omlx" / "settings.json"
TIERS = ("safe", "balanced", "aggressive", "custom")


def set_tier(tier: str, path: Path = SETTINGS, *, ceiling_gb: float | None = None) -> bool:
    """Write `tier` into the settings file. Returns True when the file changed."""
    if tier not in TIERS:
        raise ValueError(f"tier must be one of {TIERS}, got {tier!r}")
    if tier == "custom":
        if ceiling_gb is None or ceiling_gb <= 0:
            raise ValueError("custom tier requires a positive --ceiling-gb")
    data = json.loads(path.read_text())
    memory = data.setdefault("memory", {})
    changed = memory.get("memory_guard_tier") != tier
    if tier == "custom":
        ceiling = float(ceiling_gb)  # type: ignore[arg-type]
        if memory.get("memory_guard_custom_ceiling_gb") != ceiling:
            changed = True
        memory["memory_guard_tier"] = tier
        memory["memory_guard_custom_ceiling_gb"] = ceiling
    else:
        if not changed:
            return False
        memory["memory_guard_tier"] = tier
    if not changed:
        return False
    path.write_text(json.dumps(data, indent=2))
    return True


def _parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("tier", nargs="?")
    parser.add_argument("--ceiling-gb", type=float, default=None)
    parser.add_argument("--settings", default=str(SETTINGS))
    parser.add_argument("--no-restart", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = _parse(argv)
    if args.tier not in TIERS:
        print(__doc__)
        return 2
    if args.tier == "custom" and (args.ceiling_gb is None or args.ceiling_gb <= 0):
        print("custom tier requires a positive --ceiling-gb", file=sys.stderr)
        print(__doc__)
        return 2
    try:
        changed = set_tier(args.tier, path=Path(args.settings), ceiling_gb=args.ceiling_gb)
    except ValueError as err:
        print(str(err), file=sys.stderr)
        print(__doc__)
        return 2
    detail = f", ceiling_gb={args.ceiling_gb:g}" if args.tier == "custom" else ""
    print(
        f"oMLX memory guard tier: {args.tier}{detail} ({'changed' if changed else 'already set'})"
    )
    if changed and not args.no_restart:
        subprocess.run(omlx_restart_command(), check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
