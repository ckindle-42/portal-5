"""Investigate an estate (Splunk by default, or a recorded DuckDB), or resume, read or hold a record."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import jobs
from .render import front_page
from .replay import replay
from .team import coverage


def _report(record: dict[str, object]) -> int:
    shown = {**record, "page": front_page(record, coverage(record))}
    print(
        json.dumps(
            {
                k: shown.get(k)
                for k in (
                    "status",
                    "page",
                    "report",
                    "checks",
                    "unknown_references",
                    "hold",
                    "error",
                )
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if record["status"] == "complete" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--replay", metavar="ID", help="verify a completed record offline")
    action.add_argument("--resume", metavar="ID", help="continue from the private record")
    action.add_argument("--cancel", metavar="ID", help="stop at the next checkpoint")
    action.add_argument("--hold", metavar="ID", help="keep this run past the twenty most recent")
    action.add_argument("--release", metavar="ID", help="let this run be pruned again")
    parser.add_argument("--estate", type=Path, help="a recorded DuckDB file; omit to read Splunk")
    parser.add_argument(
        "--indexes", help="comma-separated Splunk indexes; default every readable one"
    )
    parser.add_argument(
        "--start", help="window start: epoch seconds or a UTC date, e.g. 2026-08-20"
    )
    parser.add_argument("--end", help="window end (exclusive): epoch seconds or a UTC date")
    parser.add_argument(
        "--budget", type=int, default=jobs.DEFAULT_QUERY_BUDGET, help="queries per investigator"
    )
    parser.add_argument(
        "--lead-budget", type=int, default=jobs.DEFAULT_LEAD_BUDGET, help="queries for the lead"
    )
    parser.add_argument(
        "--parts", type=int, default=jobs.DEFAULT_PARTS, help="at most this many parts"
    )
    parser.add_argument(
        "--parallel",
        type=int,
        default=jobs.DEFAULT_PARALLEL,
        help="investigators at work at once",
    )
    args = parser.parse_args()
    try:
        if args.replay:
            print(json.dumps(replay(jobs.load(args.replay))))
            return 0
        if args.cancel:
            print(json.dumps(jobs.cancel(args.cancel)))
            return 0
        if args.hold:
            print(json.dumps(jobs.hold(args.hold)))
            return 0
        if args.release:
            print(json.dumps(jobs.hold(args.release, False)))
            return 0
    except (ValueError, RuntimeError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    if args.resume:
        run_id = args.resume
    else:
        if args.start is None or args.end is None:
            parser.error("starting an investigation requires --start and --end")
        try:
            run_id = jobs.create(
                args.estate,
                jobs.window_of(args.start, args.end),
                args.budget,
                None,
                args.parts,
                args.parallel,
                args.lead_budget,
                [name for name in (args.indexes or "").split(",") if name.strip()],
            )
        except (ValueError, FileNotFoundError) as exc:
            print(json.dumps({"error": str(exc)}))
            return 2
    print(
        json.dumps({"id": run_id, "record": str(jobs.directory(run_id) / "record.json")}),
        flush=True,
    )
    jobs.resume(run_id)
    return _report(jobs.load(run_id))


if __name__ == "__main__":
    raise SystemExit(main())
