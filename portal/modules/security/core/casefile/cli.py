"""Command-line entry point for evidence-pack investigations and baseline hunts."""

from __future__ import annotations

import argparse
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from .engine import investigate
from .evidence import ENTITY_TYPES, hunt, pivot_guard, require_investigation_entity
from .scope import scope_case

_INDEX = re.compile(r"^[A-Za-z0-9_.-]+$")


def _instant(value: str) -> float:
    try:
        return float(value)
    except ValueError:
        pass
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        moment = datetime.combine(date.fromisoformat(value), datetime.min.time())
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).timestamp()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="casefile")
    actions = parser.add_subparsers(dest="action", required=True)
    inspect = actions.add_parser(
        "investigate", help="assemble evidence and return a cited four-axis analyst receipt"
    )
    inspect.add_argument("--index", required=True)
    inspect.add_argument("--entity", required=True)
    inspect.add_argument("--entity-type", choices=ENTITY_TYPES, default="host")
    inspect.add_argument("--start", required=True, help="UTC date, ISO timestamp or epoch seconds")
    inspect.add_argument(
        "--end", required=True, help="exclusive UTC date, ISO timestamp or epoch seconds"
    )
    inspect.add_argument(
        "--seed",
        type=Path,
        help="optional JSON lead context; ESCU seed uses type=escu and a detection_name",
    )
    baseline = actions.add_parser("hunt", help="rank leads without requiring an alert")
    baseline.add_argument("--index", required=True)
    baseline.add_argument(
        "--start",
        help="UTC date, ISO timestamp or epoch seconds; omit with --end to hunt the index's active span",
    )
    baseline.add_argument(
        "--end",
        help="exclusive UTC date, ISO timestamp or epoch seconds; omit with --start to hunt the index's active span",
    )
    scope = actions.add_parser("scope", help="sweep grounded indicators across an estate")
    scope.add_argument("--case", type=Path, help="malicious investigate JSON receipt")
    scope.add_argument("--index", help="one Splunk index; required for on-demand indicators")
    scope.add_argument("--start", help="UTC date, ISO timestamp or epoch seconds")
    scope.add_argument("--end", help="exclusive UTC date, ISO timestamp or epoch seconds")
    scope.add_argument(
        "--indicator",
        action="append",
        default=[],
        help="on-demand structural indicator as type:value; may repeat",
    )
    guard = actions.add_parser(
        "pivot-guard", help="check whether an entity should receive a summary-only pivot"
    )
    guard.add_argument("--index", required=True)
    guard.add_argument("--entity", required=True)
    guard.add_argument("--entity-type", choices=ENTITY_TYPES, required=True)
    guard.add_argument("--start", required=True, help="baseline UTC start, inclusive")
    guard.add_argument("--end", required=True, help="baseline UTC end, exclusive")
    guard.add_argument("--lead-entity-type", choices=ENTITY_TYPES)
    guard.add_argument("--lead-entity")
    return parser


def _seed(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("--seed must name a JSON object")
    return value


def _run_scope(args: argparse.Namespace) -> dict[str, Any]:
    indicators = []
    for value in args.indicator:
        kind, separator, indicator = value.partition(":")
        if not separator or not kind or not indicator:
            raise ValueError("--indicator must be type:value")
        indicators.append((kind, indicator))
    if args.case:
        if args.index or args.start or args.end:
            raise ValueError("--case supplies the index and time window")
        report = json.loads(args.case.read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("--case must name an investigation JSON object")
        return scope_case(case_report=report, on_demand=indicators)
    if not args.index or not args.start or not args.end:
        raise ValueError("scope without --case requires --index, --start and --end")
    if not _INDEX.fullmatch(args.index):
        raise ValueError("--index must be one Splunk index name")
    return scope_case(
        index=args.index,
        start=_instant(args.start),
        end=_instant(args.end),
        on_demand=indicators,
    )


def _run(args: argparse.Namespace) -> dict[str, Any]:
    if args.action == "scope":
        return _run_scope(args)
    if not _INDEX.fullmatch(args.index):
        raise ValueError("--index must be one Splunk index name")
    if args.action == "hunt":
        if (args.start is None) != (args.end is None):
            raise ValueError("--start and --end must be given together or omitted together")
        start = _instant(args.start) if args.start else None
        end = _instant(args.end) if args.end else None
        if start is not None and end is not None and end <= start:
            raise ValueError("--end must be after --start")
        return hunt(args.index, start, end)
    start, end = _instant(args.start), _instant(args.end)
    if end <= start:
        raise ValueError("--end must be after --start")
    if args.action == "pivot-guard":
        require_investigation_entity(args.entity)
        if bool(args.lead_entity_type) != bool(args.lead_entity):
            raise ValueError("--lead-entity-type and --lead-entity must be supplied together")
        if args.lead_entity:
            require_investigation_entity(args.lead_entity)
        return pivot_guard(
            args.index,
            args.entity_type,
            args.entity,
            start,
            end,
            args.lead_entity_type,
            args.lead_entity,
        )
    require_investigation_entity(args.entity)
    return investigate(
        args.index,
        args.entity_type,
        args.entity,
        start,
        end,
        _seed(args.seed),
    )


def main() -> int:
    args = _parser().parse_args()
    try:
        result = _run(args)
    except (OSError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        result = {"status": "blocked", "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in {"complete", "needs_analyst"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
