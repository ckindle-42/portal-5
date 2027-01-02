"""DOC1 extractor A/B harness (docling vs MinerU 4); see docs/EXTRACTOR_AB_PROTOCOL_V1.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import time
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from portal.platform.uv_tool import find_uv

#: pages this thin defines as "scan-like" for the scoring step (protocol §3).
SCAN_TEXT_FLOOR_CHARS = 32
_RENDER_DPI = 150
#: Runs inside the isolated venv: one parse, saved as Markdown and as structured JSON.
_MINERU_PARSE = """
import sys
from pathlib import Path
from mineru import parse

if __name__ == "__main__":
    source, out, tier = sys.argv[1:4]
    result = parse(source, tier=tier)
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    stem = Path(source).stem
    (target / f"{stem}.md").write_text(result.markdown(), encoding="utf-8")
    (target / f"{stem}.json").write_text(
        result.to_json(), encoding="utf-8"
    )
"""
#: standard PDFs only — the table-heavy CIP standards, not their plans/RSAWs.
_EXCLUDE_SUFFIXES = ("-implementation-plan.pdf", "-technical-rationale.pdf", "-rsaw.pdf")


def _gate() -> None:
    """Refuse unless the module is toggled on through the module mechanism."""
    env = os.environ.get("PORTAL_ENABLE_EXTRACTOR_AB", "").lower() in ("true", "1", "yes")
    if env:
        return
    from portal.platform.modules import enabled_modules

    if "extractor_ab" not in enabled_modules():
        raise SystemExit(
            "extractor_ab is disabled: set modules.extractor_ab.enabled: true in "
            "config/portal.yaml (portal module enable extractor_ab --yes), or export "
            "PORTAL_ENABLE_EXTRACTOR_AB=1 for a one-off bench run."
        )


def _git_rev() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10
        )
        return out.stdout.strip()
    except Exception:  # noqa: BLE001 — provenance is best-effort, never fatal
        return "unknown"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _select_documents(corpus_dir: Path, include: str, limit: int) -> list[Path]:
    names = sorted(p for p in corpus_dir.glob(include) if p.is_file())
    standards = [p for p in names if not p.name.lower().endswith(_EXCLUDE_SUFFIXES)]
    return standards[:limit] if limit else standards


def _pdf_pages(path: Path) -> tuple[int, list[int]]:
    """(page count, per-page text-layer char lengths) via pymupdf."""
    import pymupdf

    with pymupdf.open(str(path)) as doc:  # type: ignore[no-untyped-call]
        lengths = [len(str(page.get_text("text")).strip()) for page in doc]
    return len(lengths), lengths


class _HtmlTableCounter(HTMLParser):
    """Count <tr>/<td>/<th> and non-empty cells in a MinerU table_body."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows = 0
        self.cells = 0
        self.cells_nonempty = 0
        self._in_cell = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows += 1
        elif tag in ("td", "th"):
            self.cells += 1
            self._in_cell = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._in_cell:
            if "".join(self._buf).strip():
                self.cells_nonempty += 1
            self._in_cell = False

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._buf.append(data)


def _docling_tables(doc: Any) -> list[dict[str, Any]]:
    """Per-table (page, rows, cells) straight off the DoclingDocument grid."""
    out: list[dict[str, Any]] = []
    for item, _level in doc.iterate_items():
        if type(item).__name__ != "TableItem":
            continue
        data = getattr(item, "data", None)
        grid = list(getattr(data, "grid", []) or [])
        rows = len(grid)
        cells = sum(len(row) for row in grid)
        nonempty = sum(
            1 for row in grid for cell in row if str(getattr(cell, "text", "") or "").strip()
        )
        prov = getattr(item, "prov", [])
        page = int(prov[0].page_no) if prov else 0
        out.append({"page": page, "rows": rows, "cells": cells, "cells_nonempty": nonempty})
    return out


def _run_docling(path: Path, arm_dir: Path) -> dict[str, Any]:
    """The production extraction path, instrumented by the capture module."""
    started = time.monotonic()
    try:
        import asyncio

        from portal.modules.compliance.core.capture import capture_document, fidelity_report
        from portal.platform.retrieval.extraction import read_document
    except Exception as exc:  # noqa: BLE001
        return {"status": f"import-failed: {type(exc).__name__}: {exc}"}
    try:
        md, doc = asyncio.run(read_document(path))
    except Exception as exc:  # noqa: BLE001
        return {"status": f"error: {type(exc).__name__}: {exc}"}
    if doc is None:
        return {"status": "error: reader returned no document"}
    captured = capture_document(path, doc=doc)
    report = fidelity_report(captured)
    tables = _docling_tables(doc)
    md_path = arm_dir / f"{path.stem}.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(str(md), encoding="utf-8")
    return {
        "status": "ok",
        "markdown_chars": len(str(md)),
        "tables": len(tables),
        "table_rows": sum(t["rows"] for t in tables),
        "table_cells": sum(t["cells"] for t in tables),
        "table_cells_nonempty": sum(t["cells_nonempty"] for t in tables),
        "table_pages": sorted({t["page"] for t in tables if t["page"]}),
        "fidelity": report,
        "seconds": round(time.monotonic() - started, 2),
    }


def _ensure_mineru_venv(venv_dir: Path, spec: str, fresh: bool) -> dict[str, Any]:
    """Idempotent isolated-venv bootstrap; the portal venv is never touched."""
    uv = find_uv()
    if uv is None:
        return {"status": "error: uv is not installed on this host"}
    bin_mineru = venv_dir / "bin" / "mineru-kit"
    if bin_mineru.exists() and not fresh:
        info: dict[str, Any] = {"status": "ok", "venv": str(venv_dir), "bootstrapped": False}
    else:
        if fresh and venv_dir.exists():
            shutil.rmtree(venv_dir)
        venv_dir.parent.mkdir(parents=True, exist_ok=True)
        for cmd in (
            [uv, "venv", "--python", "3.12", str(venv_dir)],
            [uv, "pip", "install", "--python", str(venv_dir / "bin" / "python"), spec],
        ):
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603
            if proc.returncode != 0:
                return {
                    "status": f"error: {' '.join(cmd[:2])} failed",
                    "stderr_tail": proc.stderr[-800:],
                }
        info = {"status": "ok", "venv": str(venv_dir), "bootstrapped": True}
    ver = subprocess.run(  # noqa: S603
        [
            str(venv_dir / "bin" / "python"),
            "-c",
            "import importlib.metadata as m; print(m.version('mineru'))",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    info["installed_version"] = ver.stdout.strip() or f"unknown ({ver.stderr.strip()[:120]})"
    lic = subprocess.run(  # noqa: S603
        [
            str(venv_dir / "bin" / "python"),
            "-c",
            "import importlib.metadata as m; print(m.metadata('mineru').get('License-Expression'))",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    info["license"] = lic.stdout.strip() or "unknown"
    return info


def _table_bodies(node: Any) -> list[str]:
    """Every table's HTML below one page of MinerU structured JSON."""
    if isinstance(node, list):
        return [html for child in node for html in _table_bodies(child)]
    if not isinstance(node, dict):
        return []
    if node.get("type") == "table_body":
        return [text for text in _strings(node) if "<table" in text][:1]
    return [html for child in node.values() for html in _table_bodies(child)]


def _strings(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node]
    children = node.values() if isinstance(node, dict) else node if isinstance(node, list) else ()
    return [text for child in children for text in _strings(child)]


def _mineru_tables(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    """Per-table (page, rows, cells) from MinerU's structured JSON."""
    out: list[dict[str, Any]] = []
    for page in parsed["pages"]:
        for html in _table_bodies(page):
            counter = _HtmlTableCounter()
            counter.feed(html)
            out.append(
                {
                    "page": int(page["page_idx"]) + 1,
                    "rows": counter.rows,
                    "cells": counter.cells,
                    "cells_nonempty": counter.cells_nonempty,
                }
            )
    return out


def _run_mineru(path: Path, arm_dir: Path, venv_dir: Path, tier: str) -> dict[str, Any]:
    started = time.monotonic()
    arm_dir.mkdir(parents=True, exist_ok=True)
    script = arm_dir.parent / "parse_one.py"
    script.write_text(_MINERU_PARSE, encoding="utf-8")
    cmd = [str(venv_dir / "bin" / "python"), str(script), str(path), str(arm_dir), tier]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603
    seconds = round(time.monotonic() - started, 2)
    if proc.returncode != 0:
        return {
            "status": f"error: mineru exit {proc.returncode}",
            "stderr_tail": proc.stderr[-800:],
            "seconds": seconds,
        }
    parsed = json.loads((arm_dir / f"{path.stem}.json").read_text(encoding="utf-8"))
    tables = _mineru_tables(parsed)
    return {
        "status": "ok",
        "ran": parsed["extensions"]["mineru"],
        "markdown_chars": len((arm_dir / f"{path.stem}.md").read_text(encoding="utf-8")),
        "tables": len(tables),
        "table_rows": sum(t["rows"] for t in tables),
        "table_cells": sum(t["cells"] for t in tables),
        "table_cells_nonempty": sum(t["cells_nonempty"] for t in tables),
        "table_pages": sorted({t["page"] for t in tables if t["page"]}),
        "seconds": seconds,
    }


def _render_pages(path: Path, pages: list[int], out_dir: Path) -> list[str]:
    import pymupdf

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    with pymupdf.open(str(path)) as doc:  # type: ignore[no-untyped-call]
        for no in pages:
            if not 1 <= no <= len(doc):
                continue
            pix = doc[no - 1].get_pixmap(dpi=_RENDER_DPI)
            rel = f"{path.stem}/page-{no:03d}.png"
            target = out_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            pix.save(str(target))
            written.append(rel)
    return written


def _score_pages(
    path: Path,
    page_count: int,
    text_lens: list[int],
    arm_results: list[dict[str, Any]],
    out_dir: Path,
) -> list[str]:
    """Table-bearing pages from every arm plus scan-like pages (protocol §3)."""
    pages: set[int] = set()
    for arm in arm_results:
        pages.update(int(p) for p in arm.get("table_pages", []))
    pages.update(i + 1 for i, n in enumerate(text_lens) if n < SCAN_TEXT_FLOOR_CHARS)
    ordered = sorted(p for p in pages if 1 <= p <= page_count)
    return _render_pages(path, ordered, out_dir / "score_pages") if ordered else []


def _process_document(
    path: Path,
    run_dir: Path,
    venv_dir: Path,
    tier: str,
    mineru_env: dict[str, Any],
    no_render: bool,
) -> dict[str, Any]:
    """Both arms over one document, plus its score pages and identity."""
    pages, text_lens = _pdf_pages(path)
    entry: dict[str, Any] = {
        "name": path.name,
        "sha256": _sha256(path),
        "bytes": path.stat().st_size,
        "pages": pages,
    }
    docling_res = _run_docling(path, run_dir / "docling")
    entry["docling"] = docling_res
    if mineru_env.get("status") == "skipped by flag":
        entry["mineru"] = {"status": "skipped by flag"}
    elif mineru_env.get("status") != "ok":
        entry["mineru"] = {"status": f"engine-unavailable: {mineru_env.get('status')}"}
    else:
        entry["mineru"] = _run_mineru(path, run_dir / "mineru" / path.stem, venv_dir, tier)
    if not no_render:
        entry["score_pages"] = _score_pages(
            path, pages, text_lens, [docling_res, entry["mineru"]], run_dir
        )
    print(
        f"[extractor_ab] {path.name}: pages={pages} "
        f"docling={entry['docling'].get('status')} mineru={entry['mineru'].get('status')}"
    )
    return entry


def main(argv: list[str] | None = None) -> int:
    _gate()
    repo = Path(__file__).resolve().parents[3]
    ap = argparse.ArgumentParser(prog="python -m portal.modules.extractor_ab")
    ap.add_argument(
        "--corpus-dir",
        type=Path,
        default=repo / "portal/modules/compliance/data/private/nerc_official",
    )
    ap.add_argument("--include", default="cip-*.pdf")
    ap.add_argument("--limit", type=int, default=0, help="first N documents in sorted order")
    ap.add_argument("--out", type=Path, default=None, help="run directory (default scratch)")
    ap.add_argument("--venv-dir", type=Path, default=None, help="isolated MinerU venv location")
    ap.add_argument("--mineru-spec", default="mineru>=4.5,<5")
    ap.add_argument("--mineru-tier", default="standard")
    ap.add_argument("--fresh-venv", action="store_true")
    ap.add_argument("--skip-mineru", action="store_true", help="docling arm only")
    ap.add_argument("--no-render", action="store_true", help="skip score-page rendering")
    args = ap.parse_args(argv)

    corpus = args.corpus_dir.resolve()
    if not corpus.is_dir():
        raise SystemExit(f"corpus dir not found: {corpus}")
    docs = _select_documents(corpus, args.include, args.limit)
    if not docs:
        raise SystemExit(f"no documents match {args.include!r} under {corpus}")

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = args.out or (repo / "coding_task/scratch/extractor_ab" / f"run-{stamp}")
    run_dir.mkdir(parents=True, exist_ok=True)
    venv_dir = (args.venv_dir or run_dir / "venv-mineru").resolve()

    import importlib.metadata as _md

    engines: dict[str, Any] = {
        "docling": {
            "version": _md.version("docling"),
            "source": "portal venv / Dockerfile.mcp Docling floor 2.156.0 / uv.lock",
        }
    }
    mineru_env: dict[str, Any] = (
        {"status": "skipped by flag"}
        if args.skip_mineru
        else _ensure_mineru_venv(venv_dir, args.mineru_spec, args.fresh_venv)
    )
    engines["mineru"] = {"spec": args.mineru_spec, "tier": args.mineru_tier, **mineru_env}

    rows = [
        _process_document(path, run_dir, venv_dir, args.mineru_tier, mineru_env, args.no_render)
        for path in docs
    ]

    receipt = {
        "brief": "DOC1_EXTRACTOR_AB_20261206",
        "protocol": "docs/EXTRACTOR_AB_PROTOCOL_V1.md",
        "run_dir": str(run_dir),
        "started": stamp,
        "git_rev": _git_rev(),
        "host": {"platform": platform.platform(), "machine": platform.machine()},
        "corpus": {"dir": str(corpus), "include": args.include, "documents": rows},
        "engines": engines,
        "scan_page_floor_chars": SCAN_TEXT_FLOOR_CHARS,
    }
    receipt_path = run_dir / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(f"[extractor_ab] receipt: {receipt_path}")
    return 0
