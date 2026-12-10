"""``compliance-gap``: judge an operator's documents against one requirement, or re-check a report."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from portal.modules.compliance.core import gap_analysis
from portal.modules.compliance.core.gap_analysis.records import CURRENT, GapReport, Revalidation
from portal.modules.compliance.core.gap_analysis.render import (
    report_markdown,
    revalidation_markdown,
)
from portal.modules.compliance.core.repository import Repository

_OK = ("complete", CURRENT)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compliance-gap",
        description=(
            "Judge every Part of a NERC CIP requirement against the operator's policy and "
            "procedure documents, element by element, and store the typed report in the "
            "given store. Pass a store copy: the report is written into it."
        ),
    )
    parser.add_argument(
        "--requirement",
        help='a requirement address, e.g. "CIP-007-6 R2" or "CIP-007-6 R2 Part 2.2"',
    )
    parser.add_argument(
        "--revalidate",
        metavar="REPORT_ID",
        help="re-read both revisions of every stored record of one report",
    )
    parser.add_argument("--store", required=True, help="path to the compliance store")
    parser.add_argument(
        "--out",
        action="append",
        default=[],
        metavar="PATH",
        help="write the report here (.json or .md); may be repeated",
    )
    return parser


def _write(path: Path, result: GapReport | Revalidation) -> Path:
    if path.suffix.lower() == ".json":
        text = result.model_dump_json(indent=2) + "\n"
    elif path.suffix.lower() == ".md":
        text = (
            report_markdown(result)
            if isinstance(result, GapReport)
            else revalidation_markdown(result)
        )
    else:
        raise ValueError(f"{path} must end in .json or .md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _summary(result: GapReport | Revalidation, written: list[str]) -> dict[str, Any]:
    if isinstance(result, GapReport):
        return {
            "status": result.status,
            "report_id": result.report_id,
            "requirement_ref": result.requirement_ref,
            "out": written,
            "summary": result.summary,
            "context": result.context,
            **({"error": result.error} if result.error else {}),
        }
    stale = [record for record in result.records if record["revalidation"] != CURRENT]
    return {
        "status": result.status,
        "report_id": result.report_id,
        "out": written,
        "records": len(result.records),
        "needs_revalidation": stale,
    }


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if bool(args.requirement) == bool(args.revalidate):
        _parser().error("give exactly one of --requirement or --revalidate")
    if args.requirement and not args.out:
        _parser().error("--requirement needs at least one --out path (.json or .md)")
    for out in args.out:
        if Path(out).suffix.lower() not in (".json", ".md"):
            _parser().error(f"--out {out} must end in .json or .md")
    repo = None
    try:
        store = Path(args.store).expanduser()
        if not store.is_file():
            raise FileNotFoundError(f"store does not exist: {store}")
        repo = Repository(store)
        if args.revalidate:
            result: GapReport | Revalidation = gap_analysis.revalidate(repo, args.revalidate)
        else:
            result = gap_analysis.analyse(
                repo,
                str(args.requirement),
                progress=lambda line: print(line, file=sys.stderr, flush=True),
            )
        written = [str(_write(Path(out).expanduser(), result)) for out in args.out]
        print(json.dumps(_summary(result, written), indent=2, ensure_ascii=False))
        return 0 if result.status in _OK else 1
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"compliance-gap: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        if repo is not None:
            repo.close()


if __name__ == "__main__":
    raise SystemExit(main())
