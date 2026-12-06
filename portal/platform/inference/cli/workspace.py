"""``portal workspace <cmd>`` — workspace operations."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
from typing import Annotated

import typer
import yaml

from portal.platform.inference.config import PORTAL_YAML
from portal.platform.mcp_host.workspace import (
    apply_workspace_clean,
    get_workspace_root,
    parse_retention_age,
    plan_workspace_clean,
)

from ._apps import workspace_app
from ._common import _fmt_size

_RETENTION_YAML = PORTAL_YAML.with_name("workspace_retention.yaml")


@workspace_app.command("init")
def workspace_init() -> None:
    """Initialize ${AI_OUTPUT_DIR} structure (uploads + generated/*)."""
    ws_root = Path(os.environ.get("AI_OUTPUT_DIR", str(Path.home() / "AI_Output")))
    subdirs = [
        "uploads",
        "generated/transcripts",
        "generated/documents",
        "generated/images",
        "generated/videos",
        "generated/music",
        "generated/speech",
    ]
    for sub in subdirs:
        (ws_root / sub).mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        ws_root.chmod(0o775)
    typer.echo("✅ Workspace structure created")
    typer.echo(f"   {ws_root}/")
    for sub in subdirs:
        typer.echo(f"   {ws_root / sub}/")


@workspace_app.command("status")
def workspace_status() -> None:
    """Print workspace state — paths, sizes, file counts."""
    ws_root = Path(os.environ.get("AI_OUTPUT_DIR", str(Path.home() / "AI_Output")))
    if not ws_root.exists():
        typer.echo(f"❌ Workspace not initialized at: {ws_root}", err=True)
        typer.echo("   Run: portal workspace init", err=True)
        raise typer.Exit(code=1)

    typer.echo(f"Workspace: {ws_root}")
    typer.echo("")
    typer.echo(f"{'Path':<30} {'Files':>10} {'Size':>10}")
    typer.echo(f"{'─' * 30} {'─' * 10} {'─' * 10}")

    dirs = [
        "uploads",
        "generated/transcripts",
        "generated/documents",
        "generated/images",
        "generated/videos",
        "generated/music",
        "generated/speech",
    ]
    for d in dirs:
        dp = ws_root / d
        if dp.exists():
            n = sum(1 for _ in dp.rglob("*") if _.is_file())
            s = sum(_.stat().st_size for _ in dp.rglob("*") if _.is_file())
            s_str = _fmt_size(s)
            typer.echo(f"{d:<30} {n:>10} {s_str:>10}")
    typer.echo("")

    total_s = sum(_.stat().st_size for _ in ws_root.rglob("*") if _.is_file())
    typer.echo(f"Total: {_fmt_size(total_s)}")


@workspace_app.command("show")
def workspace_show() -> None:
    """Show workspace mount paths (host + container)."""
    ws_root = Path(os.environ.get("AI_OUTPUT_DIR", str(Path.home() / "AI_Output")))
    typer.echo(f"Workspace root (host):     {ws_root}")
    typer.echo("Workspace root (container): /workspace")
    typer.echo(f"OWUI uploads (host):       {ws_root / 'uploads'}/")
    typer.echo("OWUI uploads (container):  /app/backend/data/uploads/")
    typer.echo("")
    typer.echo("Generated subdirs:")
    for cat in ["transcripts", "documents", "images", "videos", "music", "speech"]:
        typer.echo(f"  {cat}: {ws_root / 'generated' / cat}/")


def _fmt_age(seconds: float) -> str:
    for unit, div in (("d", 86400.0), ("h", 3600.0), ("m", 60.0)):
        if seconds >= div:
            return f"{seconds / div:.1f}{unit}"
    return f"{seconds:.0f}s"


def _policy_label(max_age: int | None) -> str:
    return "never" if max_age is None else _fmt_age(float(max_age))


def _load_retention(path: Path) -> dict[str, int | None]:
    doc = yaml.safe_load(path.read_text()) or {}
    categories = doc.get("categories")
    if not isinstance(categories, dict) or not categories:
        raise ValueError(f"{path}: missing a non-empty 'categories:' mapping")
    return {str(k): parse_retention_age(str(v)) for k, v in categories.items()}


@workspace_app.command("clean")
def workspace_clean(
    category: Annotated[
        list[str] | None,
        typer.Option("--category", "-c", help="Limit to these generated/ categories (repeatable)."),
    ] = None,
    apply: Annotated[
        bool,
        typer.Option("--apply", help="Delete the stale files. Without this flag: dry run only."),
    ] = False,
) -> None:
    """Dry-run (default) or apply per-category retention over generated/. uploads/ untouched."""
    if not _RETENTION_YAML.is_file():
        typer.echo(f"❌ No retention policy at {_RETENTION_YAML}", err=True)
        raise typer.Exit(code=1)
    try:
        retention = _load_retention(_RETENTION_YAML)
        if category:
            unknown = [c for c in category if c not in retention]
            if unknown:
                raise ValueError(
                    f"no retention entry for: {', '.join(unknown)} (policy has: {list(retention)})"
                )
            retention = {k: retention[k] for k in dict.fromkeys(category)}
        plan = plan_workspace_clean(retention)
    except ValueError as e:
        typer.echo(f"❌ {e}", err=True)
        raise typer.Exit(code=1) from e

    stale = [cand for candidates in plan.values() for cand in candidates]
    stale_bytes = sum(cand.size_bytes for cand in stale)
    mode = "APPLY" if apply else "DRY RUN"
    ws_root = get_workspace_root()
    typer.echo(f"Workspace clean ({mode}): {ws_root}")
    typer.echo(f"Policy: {_RETENTION_YAML}")
    typer.echo("")
    typer.echo(f"{'Category':<14} {'Policy':>8} {'Stale':>8} {'Size':>10}")
    typer.echo(f"{'─' * 14} {'─' * 8} {'─' * 8} {'─' * 10}")
    for cat, candidates in plan.items():
        size = sum(cand.size_bytes for cand in candidates)
        typer.echo(
            f"{cat:<14} {_policy_label(retention[cat]):>8} {len(candidates):>8} {_fmt_size(size):>10}"
        )
    if stale:
        typer.echo("")
        for cand in stale:
            rel = cand.path.relative_to(ws_root)
            typer.echo(f"  {rel}  age={_fmt_age(cand.age_seconds)}  {_fmt_size(cand.size_bytes)}")
    typer.echo("")
    if apply:
        removed = apply_workspace_clean(plan)
        typer.echo(
            f"Deleted {removed} of {len(stale)} planned file(s) under {ws_root / 'generated'}"
        )
    else:
        typer.echo(f"Would remove: {len(stale)} file(s), {_fmt_size(stale_bytes)}")
        typer.echo("DRY RUN — nothing deleted. Re-run with --apply to delete.")
