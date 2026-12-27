"""Ordered check registry for validate_system.py.
Slug is identity, label is display. Assert slug AND label uniqueness at import.

Ordering is explicit (``order=``) rather than insertion-ordered because the
canonical check sequence interleaves the family modules (config's C/D sit
inside inference's A–H; wiki's AJ/BR–BT interleave security_bench, blue,
and telemetry), so import order alone cannot reproduce the golden sequence.
Checks without an explicit order sort after all ordered checks, preserving
insertion order among themselves.

register() works both as a plain call ``register(slug, label, fn)`` and as a
parameterized decorator ``@register(slug, label, order=N)``.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

_CHECKS: list[tuple[str, str, Callable[..., Any]]] = []
_ORDER: dict[str, int] = {}


def register(
    slug: str, label: str, fn: Callable[..., Any] | None = None, *, order: int | None = None
) -> Callable[..., Any]:
    assert slug not in {s for s, _, _ in _CHECKS}, f"duplicate slug {slug}"
    assert label not in {lb for _, lb, _ in _CHECKS}, f"duplicate label {label}"

    def _decorate(func: Callable[..., Any]) -> Callable[..., Any]:
        _CHECKS.append((slug, label, func))
        if order is not None:
            _ORDER[slug] = order
        return func

    if fn is not None:
        return _decorate(fn)
    return _decorate


def all_checks() -> list[tuple[str, str, Callable[..., Any]]]:
    if _ORDER:
        return sorted(_CHECKS, key=lambda c: _ORDER.get(c[0], len(_CHECKS)))
    return list(_CHECKS)


def run_registered(slugs: tuple[str, ...]) -> int:
    """Run the named registered checks directly; exit 1 on FAIL, 2 on unknown slug."""
    # The package import already registered the module; re-running its decorators aborts.
    module_dir = Path(__file__).resolve().parent
    repo_root = str(module_dir.parent.parent)
    # the module dir on sys.path shadows stdlib `platform` for numpy — pin the repo root
    sys.path[:] = [repo_root] + [
        entry
        for entry in sys.path
        if Path(entry or ".").resolve() not in (module_dir, Path(repo_root))
    ]
    known = {slug: (label, fn) for slug, label, fn in all_checks()}
    missing = [slug for slug in slugs if slug not in known]
    if missing:
        print(f"unknown check slug(s): {', '.join(missing)}", file=sys.stderr)
        return 2
    failed = 0
    for slug in slugs:
        label, fn = known[slug]
        status, detail, _ = fn()
        line = f"{status} {slug} — {label}"
        if detail:
            line += f": {detail}"
        print(line)
        if status == "FAIL":
            failed += 1
    return 1 if failed else 0
