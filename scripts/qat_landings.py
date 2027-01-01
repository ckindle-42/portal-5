#!/usr/bin/env python3
"""Landing QAT: a day's landed commits -> a QAT selection -> one report (docs/QAT_LANDING_CHECKS.md)."""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
MAP_REL = "config/qat_landing_map.yaml"
RUN_REL = "results/qat"
CASE_TOKEN = re.compile(r"^(?:p0|s[0-9]|lc)-")

#: Aggregate verdict order: a row takes its worst case/check status.
RANK = {"PASS": 0, "WARN": 1, "SKIP": 2, "BLOCKED": 3, "MISSING": 4, "UNGRADED": 5, "FAIL": 6}


@dataclass(frozen=True)
class Check:
    command: tuple[str, ...]
    expect_exit: int = 0
    contains: str = ""
    expectation: str = ""


@dataclass(frozen=True)
class Landing:
    id: str
    title: str = ""
    subjects: tuple[str, ...] = ()
    paths: tuple[str, ...] = ()
    cases: tuple[str, ...] = ()
    browser_cases: tuple[str, ...] = ()
    checks: tuple[Check, ...] = ()
    expectation: str = ""
    skip: str = ""
    note: str = ""
    superseded_by: str = ""

    def matches(self, subject: str, paths: tuple[str, ...]) -> bool:
        if any(re.search(pattern, subject) for pattern in self.subjects):
            return True
        return any(fnmatch.fnmatch(path, glob) for glob in self.paths for path in paths)


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    paths: tuple[str, ...]


@dataclass
class Row:
    """One landed commit and the checks that prove it."""

    commit: Commit
    status: str  # mapped | not-qat | unmapped
    landing: Landing | None = None
    reason: str = ""
    cases: dict[str, str] = field(default_factory=dict)
    checks: list[dict[str, str]] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        if self.status != "mapped" or self.landing is None:
            return self.status.upper()
        if self.landing.superseded_by:
            return "SUPERSEDED"
        if not (self.landing.cases or self.landing.checks):
            return "NOT-QAT"
        statuses = [*self.cases.values(), *(c["status"] for c in self.checks)]
        if not statuses:
            return "PLANNED"
        return max(statuses, key=lambda s: RANK.get(s, RANK["FAIL"]))

    @property
    def title(self) -> str:
        if self.landing is not None and self.landing.title:
            return self.landing.title
        return self.commit.subject


def _git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()[:300]}")
    return result.stdout


def day_bounds(since: str, until: str) -> tuple[str, str]:
    """Explicit day boundaries: a bare YYYY-MM-DD means 'that day, at this time of day'."""
    start = date.fromisoformat(since)
    end = date.fromisoformat(until) + timedelta(days=1)
    return f"{start.isoformat()}T00:00:00", f"{end.isoformat()}T00:00:00"


def commits_for(rev: str, since: str, until: str) -> list[Commit]:
    """Commits on rev in the window, oldest first, with the paths each one landed."""
    raw = _git("log", f"--since={since}", f"--until={until}", "--format=%H%x1f%P%x1f%s%x1e", rev)
    out: list[Commit] = []
    for record in raw.split("\x1e"):
        fields = record.strip().split("\x1f", 2)
        if len(fields) != 3:
            continue
        sha, parents, subject = fields
        parent_ids = parents.split()
        if len(parent_ids) > 1:
            continue
        diff_args = (
            ("diff", "--name-only", f"{sha}^", sha)
            if parent_ids
            else ("diff-tree", "--root", "--no-commit-id", "--name-only", "-r", sha)
        )
        out.append(Commit(sha, subject, tuple(_git(*diff_args).split())))
    return list(reversed(out))


def load_map(path: Path) -> tuple[list[Landing], tuple[str, ...], str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    landings = [
        Landing(
            id=str(entry["id"]),
            title=str(entry.get("title", "")),
            subjects=tuple(str(s) for s in entry.get("subjects") or ()),
            paths=tuple(str(p) for p in entry.get("paths") or ()),
            cases=tuple(str(c) for c in entry.get("cases") or ()),
            browser_cases=tuple(str(c) for c in entry.get("browser_cases") or ()),
            checks=tuple(_check(raw) for raw in entry.get("checks") or ()),
            expectation=str(entry.get("expectation", "")),
            skip=str(entry.get("skip", "")),
            note=str(entry.get("note", "")),
            superseded_by=str(entry.get("superseded_by", "")),
        )
        for entry in data.get("landings") or ()
    ]
    exclusions = data.get("exclusions") or {}
    return (
        landings,
        tuple(str(glob) for glob in exclusions.get("paths") or ()),
        str(exclusions.get("reason", "")),
    )


def _check(raw: dict[str, Any]) -> Check:
    return Check(
        command=tuple(str(part) for part in raw["command"]),
        expect_exit=int(raw.get("expect_exit", 0)),
        contains=str(raw.get("contains", "")),
        expectation=str(raw.get("expectation", "")),
    )


def resolve(
    commits: list[Commit], landings: list[Landing], exclusions: tuple[str, ...], reason: str
) -> list[Row]:
    rows: list[Row] = []
    for commit in commits:
        landing = next(
            (item for item in landings if item.matches(commit.subject, commit.paths)), None
        )
        if landing is not None:
            status = "not-qat" if landing.skip else "mapped"
            rows.append(Row(commit, status, landing, landing.skip))
        elif commit.paths and all(
            any(fnmatch.fnmatch(path, glob) for glob in exclusions) for path in commit.paths
        ):
            rows.append(Row(commit, "not-qat", None, reason))
        else:
            rows.append(Row(commit, "unmapped", None, "no landing entry matches — add one"))
    return rows


def selection(rows: list[Row], api_only: bool = False) -> list[str]:
    """Every QAT case id the map selects, in first-seen order, deduplicated."""
    out: dict[str, None] = {}
    for row in rows:
        if row.landing is None or row.landing.skip:
            continue
        out.update(dict.fromkeys(row.landing.cases))
        if not api_only:
            out.update(dict.fromkeys(row.landing.browser_cases))
    return list(out)


def plan_ids() -> set[str]:
    """Every scenario id the QAT registry offers (dry run: zero network/GPU)."""
    result = subprocess.run(
        [sys.executable, "-m", "live.qat", "--dry-run"],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"QAT dry-run failed: {result.stderr.strip()[-400:]}")
    tokens = (line.strip().split(" ", 1)[0] for line in result.stdout.splitlines())
    return {token for token in tokens if CASE_TOKEN.match(token)}


def qat_command(ids: list[str], run_dir: Path, api_only: bool) -> list[str]:
    command = [sys.executable, "-m", "live.qat", "--output-dir", str(run_dir)]
    if api_only:
        command.append("--api-only")
    for case_id in ids:
        command.extend(["--scenario", case_id])
    return command


def run_checks(rows: list[Row], run_dir: Path) -> None:
    """Host CLI checks from the map, each with its own log under <run>/cli/."""
    for row in rows:
        if row.landing is None:
            continue
        for index, check in enumerate(row.landing.checks):
            command = [sys.executable if part == "{python}" else part for part in check.command]
            result = subprocess.run(command, cwd=REPO, capture_output=True, text=True)
            log = run_dir / "cli" / f"{row.landing.id}-{index}.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(
                f"$ {' '.join(command)}\n\n{result.stdout}\n{result.stderr}", encoding="utf-8"
            )
            ok = result.returncode == check.expect_exit and check.contains in (
                result.stdout + result.stderr
            )
            row.checks.append(
                {
                    "command": " ".join(command),
                    "status": "PASS" if ok else "FAIL",
                    "detail": f"exit {result.returncode}",
                    "expectation": check.expectation,
                    "evidence": str(log.relative_to(run_dir)),
                }
            )


def read_results(run_dir: Path) -> dict[str, dict[str, Any]]:
    path = run_dir / "results.jsonl"
    if not path.is_file():
        return {}
    return {
        str(row.get("scenario_id")): row
        for row in (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
    }


def _missing_tools(row: dict[str, Any] | None) -> list[str]:
    """Tools a landing case declared but the live turn never completed."""
    telemetry = (row or {}).get("evidence", {}).get("tool_telemetry") or {}
    return [str(tool) for tool in telemetry.get("missing_expected_tools") or []]


def attach_results(
    rows: list[Row], results: dict[str, dict[str, Any]], api_only: bool = False
) -> None:
    for row in rows:
        if row.landing is None:
            continue
        wanted = row.landing.cases + (() if api_only else row.landing.browser_cases)
        for case_id in wanted:
            found = results.get(case_id)
            status = str(found.get("status")) if found else "MISSING"
            detail = str(found.get("detail", ""))[:200] if found else ""
            missing = _missing_tools(found)
            if missing and status == "PASS":
                status = "FAIL"
                detail = f"expected tool(s) never observed: {', '.join(missing)}"
            row.cases[case_id] = status
            if found:
                row.checks.append(
                    {
                        "command": case_id,
                        "status": status,
                        "detail": detail,
                        "chat_id": str(found.get("chat_id", "")),
                        "expectation": "",
                        "evidence": "results.jsonl",
                    }
                )


def write_report(run_dir: Path, rows: list[Row], meta: dict[str, Any]) -> Path:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.verdict] = counts.get(row.verdict, 0) + 1
    summary = ", ".join(f"{name} {count}" for name, count in sorted(counts.items()))
    lines = [
        f"# Landing QAT — {meta['since']} → {meta['until']}",
        "",
        f"- rev `{meta['rev']}`, window `{meta['start']}` → `{meta['end']}`",
        f"- {len(rows)} landed commits · {len(meta['cases'])} QAT cases selected · "
        f"{meta['checks']} host CLI check{'' if meta['checks'] == 1 else 's'}",
        f"- verdicts: {summary}",
    ]
    if meta.get("deferred"):
        lines.append(f"- browser rows deferred (--api-only): {', '.join(meta['deferred'])}")
    lines.extend(
        [
            "",
            "| landed change | commit | QAT case (verdict) | row verdict |",
            "| --- | --- | --- | --- |",
        ]
    )
    for index, row in enumerate(rows, start=1):
        cases = "<br>".join(f"`{cid}` {status}" for cid, status in row.cases.items()) or "—"
        lines.append(
            f"| {index}. {row.title} | `{row.commit.sha[:9]}` | {cases} | **{row.verdict}** |"
        )
    lines.extend(["", "## Rows", ""])
    for index, row in enumerate(rows, start=1):
        lines.extend(_row_detail(index, row, run_dir))
    path = run_dir / "LANDINGS_QAT.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _row_detail(index: int, row: Row, run_dir: Path) -> list[str]:
    lines = [
        f"### {index}. {row.title}",
        "",
        f"- commit: `{row.commit.sha[:9]}` {row.commit.subject}",
    ]
    if row.landing is not None:
        lines.append(f"- landing: `{row.landing.id}`")
        if row.landing.expectation:
            lines.append(f"- expectation: {' '.join(row.landing.expectation.split())}")
        if row.landing.superseded_by:
            lines.append(f"- superseded by: {row.landing.superseded_by}")
        if row.landing.note:
            lines.append(f"- note: {' '.join(row.landing.note.split())}")
    if row.reason and row.status != "mapped":
        lines.append(f"- not QAT: {row.reason}")
    for check in row.checks:
        if check.get("chat_id"):
            lines.append(f"- `{check['command']}` → {check['status']} (chat {check['chat_id']})")
            if check["detail"]:
                lines.append(f"  - {check['detail']}")
        else:
            lines.append(f"- `{check['command']}` → {check['status']} ({check['detail']})")
            if check["expectation"]:
                lines.append(f"  - expects: {check['expectation']}")
    evidence = [f"{run_dir.name}/results.jsonl"] if row.cases else []
    evidence += [
        str(check["evidence"])
        for check in row.checks
        if check.get("evidence") not in (None, "", "results.jsonl")
    ]
    lines.extend([f"- evidence: {', '.join(f'`{item}`' for item in evidence) or 'none'}", ""])
    return lines


def _print_rows(rows: list[Row], ids: list[str], known: set[str]) -> None:
    for row in rows:
        cases = ", ".join(row.cases or ()) or "—"
        print(f"{row.verdict:<10} {row.commit.sha[:9]} {row.title[:70]:<70} {cases}")
    unknown = [case for case in ids if case not in known]
    counts = {
        status: [row.status for row in rows].count(status)
        for status in ("mapped", "not-qat", "unmapped")
    }
    print(
        f"\nrows: {counts['mapped']} mapped, {counts['not-qat']} not-QAT, {counts['unmapped']} unmapped"
    )
    print(f"selection: {len(ids)} QAT cases, {len(ids) - len(unknown)} resolve in the registry")
    if unknown:
        print(f"unknown case ids: {', '.join(unknown)}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scripts/qat_landings.py", description=__doc__.splitlines()[0]
    )
    parser.add_argument("--since", default=date.today().isoformat(), help="first day, YYYY-MM-DD")
    parser.add_argument("--until", default="", help="last day inclusive (default: --since)")
    parser.add_argument("--rev", default="origin/main", help="rev to read landings from")
    parser.add_argument("--map", default=MAP_REL, help="lane → case map")
    parser.add_argument("--run", action="store_true", help="execute the selection live")
    parser.add_argument("--api-only", action="store_true", help="skip browser rows")
    parser.add_argument("--output-dir", default="", help="run directory (default results/qat/…)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    start, end = day_bounds(args.since, args.until or args.since)
    rows = resolve(*_commits_and_map(args.rev, start, end, Path(args.map)))
    ids = selection(rows, args.api_only)
    try:
        known = plan_ids()
    except RuntimeError as exc:
        print(f"qat_landings: {exc}", file=sys.stderr)
        return 3
    _print_rows(rows, ids, known)
    unknown = [case for case in ids if case not in known]
    if unknown and args.run:
        print(f"qat_landings: refusing to run, unmapped case ids: {unknown}", file=sys.stderr)
        return 3
    if not args.run:
        window = f"--since {args.since} --until {args.until or args.since}"
        print("\nqat : " + " ".join(qat_command(ids, Path("<run-dir>"), args.api_only)))
        print(f"run : uv run --extra dev python scripts/qat_landings.py {window} --run")
        return 2 if any(row.status == "unmapped" for row in rows) else 0
    return _execute(args, rows, ids, start, end)


def _commits_and_map(
    rev: str, start: str, end: str, map_path: Path
) -> tuple[list[Commit], list[Landing], tuple[str, ...], str]:
    try:
        commits = commits_for(rev, start, end)
        landings, exclusions, reason = load_map(REPO / map_path)
    except (RuntimeError, KeyError, ValueError) as exc:
        raise SystemExit(f"qat_landings: {exc}") from exc
    return commits, landings, exclusions, reason


def _execute(
    args: argparse.Namespace, rows: list[Row], ids: list[str], start: str, end: str
) -> int:
    stamp = datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = Path(args.output_dir) if args.output_dir else REPO / RUN_REL / f"landings_{stamp}"
    run_dir.mkdir(parents=True, exist_ok=True)
    command = qat_command(ids, run_dir, args.api_only)
    print(f"QAT   : {' '.join(command)}")
    code = subprocess.run(command, cwd=REPO).returncode
    attach_results(rows, read_results(run_dir), args.api_only)
    run_checks(rows, run_dir)
    meta = {
        "since": args.since,
        "until": args.until or args.since,
        "start": start,
        "end": end,
        "rev": args.rev,
        "cases": ids,
        "checks": sum(len(row.landing.checks) for row in rows if row.landing),
        "deferred": sorted(
            {case for row in rows if row.landing for case in row.landing.browser_cases}
        )
        if args.api_only
        else [],
    }
    report = write_report(run_dir, rows, meta)
    (run_dir / "selection.json").write_text(
        json.dumps(
            {
                "meta": meta,
                "rows": [
                    {
                        "commit": row.commit.sha,
                        "subject": row.commit.subject,
                        "landing": row.landing.id if row.landing else None,
                        "status": row.status,
                        "verdict": row.verdict,
                        "cases": row.cases,
                    }
                    for row in rows
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"report: {report}")
    if any(RANK.get(row.verdict, RANK["FAIL"]) >= RANK["MISSING"] for row in rows):
        return 1
    if any(row.status == "unmapped" for row in rows):
        return 2
    return 0 if code == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
