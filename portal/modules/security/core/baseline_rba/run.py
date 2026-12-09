"""Run the preserved baseline against a declared Splunk window."""

from __future__ import annotations

import argparse
import base64
import datetime
import json
import os
import re
import shutil
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from portal.modules.security.core.siem.spl_backend import splunk_verify

MODULE_DIR = Path(__file__).resolve().parent
REPO_ROOT = MODULE_DIR.parents[4]
SEALED_INDICES = frozenset({"hb_ait_wheeler", "hb_cloudobs_aws", "botsv1", "hb_kyoushi_s1"})
SEALED_DIR = REPO_ROOT / "results" / "baseline_rba" / "sealed"
UTC_DAY_SECONDS = 86400


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", required=True)
    parser.add_argument("--day")
    parser.add_argument("--per-day", action="store_true")
    parser.add_argument("--start", type=int)
    parser.add_argument("--end", type=int)
    parser.add_argument("--mode", choices=("windows", "cloudtrail"), required=True)
    parser.add_argument("--sysmon-source")
    parser.add_argument("--security-source")
    parser.add_argument("--cloudtrail-sourcetype")
    parser.add_argument("--sigma-root", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    return parser


def _validate(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.index):
        parser.error("--index must be a plain index name")
    if args.day is not None and not re.fullmatch(r"[A-Za-z0-9_.-]+", args.day):
        parser.error("--day must be a plain filename component")
    if args.per_day and args.index not in SEALED_INDICES:
        parser.error("--per-day requires a sealed index")
    if args.per_day and args.day is not None:
        parser.error("--day is derived from metadata when using --per-day")
    if not args.per_day and args.day is None:
        parser.error("--day is required unless using --per-day")
    if (args.start is None) != (args.end is None):
        parser.error("supply both --start and --end")
    if args.index in SEALED_INDICES and args.start is not None:
        parser.error("sealed windows are fixed by sourcetype metadata; omit --start/--end")
    if args.index not in SEALED_INDICES and args.start is None:
        parser.error("nonsealed runs require explicit --start and --end")
    if args.start is not None and args.end is not None and args.end <= args.start:
        parser.error("--end must be later than --start")
    windows_sources = args.sysmon_source or args.security_source
    if args.mode == "windows" and args.cloudtrail_sourcetype:
        parser.error("Windows mode does not accept a CloudTrail sourcetype")
    if args.mode == "cloudtrail" and windows_sources:
        parser.error("CloudTrail mode does not accept Windows sources")


def _check_result_slot(index: str, result: Path, per_day: bool = False) -> None:
    if result.exists():
        raise FileExistsError(f"result already exists: {result}")
    if index in SEALED_INDICES:
        name = f"{index}_per_day_summary.json" if per_day else f"{index}.json"
        canonical = SEALED_DIR / name
        if result.resolve() != canonical.resolve():
            raise ValueError(f"sealed result path must be {canonical}")
        if canonical.exists():
            raise FileExistsError(f"sealed set already has a result: {canonical}")


def _day_result_path(index: str, day: str) -> Path:
    return SEALED_DIR / f"{index}_{day}.json"


def _utc_day_windows(start: int, end: int) -> list[tuple[str, int, int]]:
    first_day = start // UTC_DAY_SECONDS
    last_day = (end - 1) // UTC_DAY_SECONDS
    windows = []
    for day_number in range(first_day, last_day + 1):
        day_start = max(start, day_number * UTC_DAY_SECONDS)
        day_end = min(end, (day_number + 1) * UTC_DAY_SECONDS)
        day = (
            datetime.datetime.fromtimestamp(day_number * UTC_DAY_SECONDS, datetime.UTC)
            .date()
            .isoformat()
        )
        windows.append((day, day_start, day_end))
    return windows


def _check_day_result_slots(index: str, start: int, end: int) -> None:
    for day, _day_start, _day_end in _utc_day_windows(start, end):
        path = _day_result_path(index, day)
        if path.exists():
            raise FileExistsError(f"sealed day already has a result: {path}")


def _request(
    query: str,
    start: int | None = None,
    end: int | None = None,
    output_mode: str = "json",
    extra_parameters: dict[str, str] | None = None,
) -> tuple[Request, ssl.SSLContext | None]:
    base_url = os.environ["LAB_SPLUNK_URL"].rstrip("/")
    user = os.environ["LAB_SPLUNK_USER"]
    password = os.environ["LAB_SPLUNK_PASSWORD"]
    credentials = base64.b64encode(f"{user}:{password}".encode()).decode()
    parameters = {
        "search": query,
        "output_mode": output_mode,
    }
    if start is not None and end is not None:
        parameters["earliest_time"] = str(start)
        parameters["latest_time"] = str(end)
    if extra_parameters:
        parameters.update(extra_parameters)
    request = Request(
        f"{base_url}/services/search/jobs/export",
        data=urlencode(parameters).encode(),
        headers={
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    context = None
    if base_url.lower().startswith("https:"):
        context = ssl.create_default_context()
        if not splunk_verify():
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
    return request, context


def _splunk_request(
    query: str,
    start: int | None = None,
    end: int | None = None,
    output_mode: str = "json",
    extra_parameters: dict[str, str] | None = None,
    timeout: int = 900,
) -> bytes:
    with _open_splunk_response(
        query, start, end, output_mode, extra_parameters, timeout
    ) as response:
        return bytes(response.read())


def _open_splunk_response(
    query: str,
    start: int | None = None,
    end: int | None = None,
    output_mode: str = "json",
    extra_parameters: dict[str, str] | None = None,
    timeout: int = 900,
) -> Any:
    request, context = _request(query, start, end, output_mode, extra_parameters)
    return urlopen(request, timeout=timeout, context=context)


def _metadata_sourcetypes(args: argparse.Namespace) -> list[dict[str, str]]:
    query = f"| metadata type=sourcetypes index={args.index}"
    rows: dict[str, dict[str, str]] = {}
    for line in _splunk_request(query, args.start, args.end).splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        row = event.get("result")
        if isinstance(row, dict) and row.get("sourcetype"):
            sourcetype = str(row["sourcetype"])
            rows[sourcetype] = {
                key: str(row[key])
                for key in ("sourcetype", "totalCount", "firstTime", "lastTime")
                if row.get(key) is not None
            }
    return [rows[source] for source in sorted(rows)]


def _metadata_sources(args: argparse.Namespace) -> list[dict[str, str]]:
    query = f"| metadata type=sources index={args.index}"
    rows: dict[str, dict[str, str]] = {}
    for line in _splunk_request(query, args.start, args.end).splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        row = event.get("result")
        if isinstance(row, dict) and row.get("source"):
            source = str(row["source"])
            rows[source] = {
                key: str(row[key])
                for key in ("source", "totalCount", "firstTime", "lastTime")
                if row.get(key) is not None
            }
    return [rows[source] for source in sorted(rows)]


def _selected_inputs(args: argparse.Namespace) -> list[str]:
    if args.mode == "windows":
        return [source for source in (args.sysmon_source, args.security_source) if source]
    return [args.cloudtrail_sourcetype] if args.cloudtrail_sourcetype else []


def _missing_sources(
    selected: list[str],
    metadata: list[dict[str, str]],
    field: str,
    start: int | None,
    end: int | None,
) -> list[str]:
    rows = {row[field]: row for row in metadata if row.get(field)}
    missing = []
    for source in selected:
        row = rows.get(source)
        if row is None:
            missing.append(source)
            continue
        if field == "source":
            try:
                if int(float(row["totalCount"])) <= 0:
                    missing.append(source)
                    continue
                if start is not None and end is not None:
                    first = int(float(row["firstTime"]))
                    last = int(float(row["lastTime"]))
                    if last < start or first >= end:
                        missing.append(source)
            except (KeyError, TypeError, ValueError):
                missing.append(source)
    return missing


def _has_metadata_sourcetype(metadata: list[dict[str, str]], sourcetype: str) -> bool:
    return any(row["sourcetype"] == sourcetype for row in metadata)


def _metadata_window(
    selected: list[str], metadata: list[dict[str, str]], field: str
) -> tuple[int, int] | None:
    rows = {row[field]: row for row in metadata}
    try:
        starts = [int(float(rows[source]["firstTime"])) for source in selected]
        ends = [int(float(rows[source]["lastTime"])) for source in selected]
    except (KeyError, TypeError, ValueError):
        return None
    return min(starts), max(ends) + 1


def _verify_sigma_pin(sigma_root: Path) -> tuple[Path, str]:
    version_file = MODULE_DIR / "SIGMA_VERSION.txt"
    fields = version_file.read_text(encoding="utf-8").split()
    if len(fields) < 2:
        raise ValueError(f"invalid Sigma pin: {version_file}")
    expected = fields[1]
    completed = subprocess.run(
        ["git", "-C", str(sigma_root), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    if completed.stdout.strip() != expected:
        raise ValueError(f"SigmaHQ HEAD {completed.stdout.strip()} does not match {expected}")
    rules_dir = sigma_root / "rules"
    if not rules_dir.is_dir():
        raise FileNotFoundError(f"SigmaHQ rules directory missing: {rules_dir}")
    return rules_dir, expected


def _export_sourcetype(args: argparse.Namespace, sourcetype: str, output_path: Path) -> None:
    if '"' in sourcetype or "\n" in sourcetype:
        raise ValueError("sourcetype must not contain a quote or newline")
    query = (
        f'search index={args.index} sourcetype="{sourcetype}" '
        f"earliest={args.start} latest={args.end}"
    )
    with (
        _open_splunk_response(query, args.start, args.end) as response,
        output_path.open("wb") as output,
    ):
        shutil.copyfileobj(response, output, length=1024 * 1024)


def _export_source(args: argparse.Namespace, source: str, output_path: Path) -> None:
    if '"' in source or "\n" in source:
        raise ValueError("source must not contain a quote or newline")
    # `| fields *` makes /export return search-time extractions, as the prototype's export did.
    query = (
        f'search index={args.index} source="{source}" earliest={args.start} latest={args.end}'
        " | fields *"
    )
    with (
        _open_splunk_response(query, args.start, args.end) as response,
        output_path.open("wb") as output,
    ):
        shutil.copyfileobj(response, output, length=1024 * 1024)


def _run_script(name: str, *args: str) -> str:
    completed = subprocess.run(
        [sys.executable, str(MODULE_DIR / name), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=900,
    )
    if completed.returncode:
        raise RuntimeError(f"{name} failed ({completed.returncode}): {completed.stderr.strip()}")
    return completed.stdout


def _write_result(path: Path, result: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=".baseline-rba-", suffix=".json", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _not_covered_result(
    args: argparse.Namespace,
    metadata: list[dict[str, str]],
    metadata_sourcetypes: list[dict[str, str]],
    missing: list[str],
    reason: str,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": "not_covered",
        "index": args.index,
        "day": args.day,
        "window": {"start": args.start, "end": args.end},
        "reason": reason,
    }
    if args.mode == "windows":
        result["metadata_sources"] = metadata
        result["metadata_sourcetypes"] = metadata_sourcetypes
        result["selected_sources"] = _selected_inputs(args)
        result["missing_sources"] = missing
    else:
        result["metadata_sourcetypes"] = metadata
        result["selected_sourcetypes"] = _selected_inputs(args)
        result["missing_sourcetypes"] = missing
    return result


def _load_events(
    args: argparse.Namespace, work: Path, database: Path, progress: list[str]
) -> tuple[str, dict[str, str]]:
    source_output: dict[str, str] = {}
    source_paths: tuple[Path, ...]
    if args.mode == "windows":
        sysmon_path = work / f"{args.day}_sysmon.json"
        security_path = work / f"{args.day}_security.json"
        if args.sysmon_source:
            progress[0] = "export_sysmon"
            _export_source(args, args.sysmon_source, sysmon_path)
        else:
            sysmon_path.touch()
        if args.security_source:
            progress[0] = "export_security"
            _export_source(args, args.security_source, security_path)
        else:
            security_path.touch()
        source_output["sysmon"] = str(args.sysmon_source or "")
        source_output["security"] = str(args.security_source or "")
        source_paths = (sysmon_path, security_path)
    else:
        cloudtrail_path = work / f"{args.day}_cloudtrail.json"
        source_output["cloudtrail"] = str(args.cloudtrail_sourcetype or "")
        progress[0] = "export_cloudtrail"
        _export_sourcetype(args, str(args.cloudtrail_sourcetype), cloudtrail_path)
        source_paths = (cloudtrail_path,)
    if all(path.stat().st_size == 0 for path in source_paths):
        progress[0] = "load_events"
        with sqlite3.connect(database) as connection:
            connection.execute(
                'CREATE TABLE events ("host" TEXT, "time" TEXT, "x_svc" TEXT, "x_cat" TEXT)'
            )
        load_output = "0 events 4 columns"
    elif args.mode == "windows":
        progress[0] = "load_events"
        load_output = _run_script("load.py", str(work), args.day, str(database))
    else:
        progress[0] = "load_events"
        load_output = _run_script("load_cloudtrail.py", str(cloudtrail_path), str(database))
    return load_output, source_output


def _propagation_result(
    args: argparse.Namespace,
    database: Path,
    sigma_path: Path,
    event_count: int,
    metadata_sourcetypes: list[dict[str, str]],
    progress: list[str],
) -> dict[str, Any]:
    if event_count == 0:
        return {"status": "not_applicable", "reason": "no events in this UTC day"}
    if (
        args.mode == "windows"
        and args.security_source
        and _has_metadata_sourcetype(metadata_sourcetypes, "pan:traffic")
    ):
        progress[0] = "propagate"
        propagation = subprocess.run(
            [
                sys.executable,
                str(MODULE_DIR / "propagate.py"),
                str(database),
                str(sigma_path),
                args.index,
                str(args.start),
                str(args.end),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=900,
        )
        if propagation.returncode:
            raise RuntimeError(
                f"propagate.py failed ({propagation.returncode}): {propagation.stderr.strip()}"
            )
        return {
            "status": "complete",
            "returncode": propagation.returncode,
            "stdout": propagation.stdout,
            "stderr": propagation.stderr,
        }
    if args.mode == "windows":
        return {
            "status": "not_covered",
            "reason": "requires selected Windows Security and metadata sourcetype pan:traffic",
        }
    return {
        "status": "not_applicable",
        "reason": "CloudTrail mode has no preserved host-to-IP propagation path",
    }


def _run_pipeline(
    args: argparse.Namespace,
    metadata: list[dict[str, str]],
    metadata_sourcetypes: list[dict[str, str]],
    rules_dir: Path,
    sigma_commit: str,
    progress: list[str],
) -> dict[str, Any]:
    scratch = REPO_ROOT / "coding_task" / "scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="baseline_rba_", dir=scratch) as temp:
        work = Path(temp)
        database = work / "events.sqlite"
        sigma_path = work / "sigma.json"
        load_output, source_output = _load_events(args, work, database, progress)
        with sqlite3.connect(database) as connection:
            event_count = connection.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        progress[0] = "sigma_score"
        sigma_output = _run_script("run_sigma.py", str(rules_dir), str(database), str(sigma_path))
        sigma_result = json.loads(sigma_path.read_text(encoding="utf-8"))
        propagation_result = _propagation_result(
            args, database, sigma_path, event_count, metadata_sourcetypes, progress
        )
        result: dict[str, Any] = {
            "status": "complete",
            "index": args.index,
            "day": args.day,
            "mode": args.mode,
            "window": {"start": args.start, "end": args.end},
            "sigma_commit": sigma_commit,
            "event_count": event_count,
            "sigma": sigma_result,
            "steps": {
                "load": load_output,
                "sigma_score": sigma_output,
                "propagate": propagation_result,
            },
        }
        if args.mode == "windows":
            result["metadata_sources"] = metadata
            result["metadata_sourcetypes"] = metadata_sourcetypes
            result["selected_sources"] = source_output
        else:
            result["metadata_sourcetypes"] = metadata
            result["selected_sourcetypes"] = source_output
        return result


def _failure_result(
    args: argparse.Namespace, error: Exception, step: str, started: float
) -> dict[str, Any]:
    return {
        "status": "failed",
        "index": args.index,
        "day": args.day,
        "mode": args.mode,
        "window": {"start": args.start, "end": args.end},
        "failed_step": step,
        "exception_type": type(error).__name__,
        "exception_message": str(error),
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }


def _record_failure(
    path: Path,
    args: argparse.Namespace,
    error: Exception,
    step: str,
    started: float,
) -> dict[str, Any]:
    result = _failure_result(args, error, step, started)
    try:
        _write_result(path, result)
    except Exception as write_error:
        print(
            f"baseline_rba: could not write failure result {path}: {write_error}", file=sys.stderr
        )
    print(f"baseline_rba: {step}: {type(error).__name__}: {error}", file=sys.stderr)
    return result


def _run_day(
    args: argparse.Namespace,
    result_path: Path,
    metadata: list[dict[str, str]],
    metadata_sourcetypes: list[dict[str, str]],
    rules_dir: Path,
    sigma_commit: str,
) -> tuple[dict[str, Any], int]:
    started = time.monotonic()
    progress = ["export_sysmon" if args.mode == "windows" else "export_cloudtrail"]
    try:
        result = _run_pipeline(
            args, metadata, metadata_sourcetypes, rules_dir, sigma_commit, progress
        )
        result["elapsed_seconds"] = round(time.monotonic() - started, 3)
        progress[0] = "write_result"
        _write_result(result_path, result)
        return result, 0
    except Exception as error:
        return _record_failure(result_path, args, error, progress[0], started), 1


def _per_day_summary(
    args: argparse.Namespace,
    windows: list[tuple[str, int, int]],
    results: list[dict[str, Any]],
    started: float,
) -> dict[str, Any]:
    per_day_rankings: dict[str, list[dict[str, Any]]] = {}
    per_host_max_score: dict[str, int | float] = {}
    day_results = []
    for (day, start, end), result in zip(windows, results, strict=True):
        ranked = result.get("sigma", {}).get("ranked", []) if result["status"] == "complete" else []
        per_day_rankings[day] = ranked
        for entry in ranked:
            host = str(entry["host"])
            score = entry["score"]
            per_host_max_score[host] = max(per_host_max_score.get(host, score), score)
        day_results.append(
            {
                "day": day,
                "window": {"start": start, "end": end},
                "result": str(_day_result_path(args.index, day).relative_to(REPO_ROOT)),
                "status": result["status"],
                "event_count": result.get("event_count"),
            }
        )
    return {
        "status": "failed"
        if any(result["status"] == "failed" for result in results)
        else "complete",
        "index": args.index,
        "mode": args.mode,
        "window": {"start": args.start, "end": args.end},
        "day_results": day_results,
        "per_day_rankings": per_day_rankings,
        "per_host_max_score": dict(sorted(per_host_max_score.items())),
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }


def _run_per_day(
    args: argparse.Namespace,
    metadata: list[dict[str, str]],
    metadata_sourcetypes: list[dict[str, str]],
    started: float,
    progress: list[str],
) -> int:
    progress[0] = "sigma_pin"
    try:
        rules_dir, sigma_commit = _verify_sigma_pin(args.sigma_root)
    except Exception as error:
        _record_failure(args.result, args, error, progress[0], started)
        return 1
    windows = _utc_day_windows(args.start, args.end)
    results = []
    failures = 0
    for day, start, end in windows:
        progress[0] = f"pipeline_{day}"
        day_args = argparse.Namespace(**vars(args))
        day_args.day, day_args.start, day_args.end = day, start, end
        result, status = _run_day(
            day_args,
            _day_result_path(args.index, day),
            metadata,
            metadata_sourcetypes,
            rules_dir,
            sigma_commit,
        )
        results.append(result)
        failures += status
        print(f"wrote {_day_result_path(args.index, day)}")
    progress[0] = "write_summary"
    summary = _per_day_summary(args, windows, results, started)
    _write_result(args.result, summary)
    print(f"wrote {args.result}")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    _validate(args, parser)
    started = time.monotonic()
    progress = ["result_slot"]
    try:
        _check_result_slot(args.index, args.result, args.per_day)
        progress[0] = "metadata_sourcetypes"
        metadata_sourcetypes = _metadata_sourcetypes(args)
        progress[0] = "metadata_sources"
        metadata_field = "source" if args.mode == "windows" else "sourcetype"
        metadata = _metadata_sources(args) if args.mode == "windows" else metadata_sourcetypes
        selected = _selected_inputs(args)
        missing = _missing_sources(selected, metadata, metadata_field, args.start, args.end)
        if not selected or missing:
            reason = (
                "no input selected"
                if not selected
                else "selected input absent from metadata, empty, or outside the requested window"
            )
            _write_result(
                args.result,
                _not_covered_result(args, metadata, metadata_sourcetypes, missing, reason),
            )
            print(
                f"not covered: metadata_{'sources' if args.mode == 'windows' else 'sourcetypes'}="
                f"{len(metadata)}"
            )
            return 0
        if args.index in SEALED_INDICES:
            window = _metadata_window(selected, metadata, metadata_field)
            if window is None:
                _write_result(
                    args.result,
                    _not_covered_result(
                        args,
                        metadata,
                        metadata_sourcetypes,
                        missing,
                        "selected metadata lacks numeric firstTime/lastTime",
                    ),
                )
                print("not covered: selected metadata has no full time span")
                return 0
            args.start, args.end = window
        if args.per_day:
            progress[0] = "per_day_result_slots"
            _check_day_result_slots(args.index, args.start, args.end)
            progress[0] = "per_day"
            return _run_per_day(args, metadata, metadata_sourcetypes, started, progress)
        progress[0] = "sigma_pin"
        rules_dir, sigma_commit = _verify_sigma_pin(args.sigma_root)
        progress[0] = "pipeline"
        result = _run_pipeline(
            args, metadata, metadata_sourcetypes, rules_dir, sigma_commit, progress
        )
        result["elapsed_seconds"] = round(time.monotonic() - started, 3)
        progress[0] = "write_result"
        _write_result(args.result, result)
    except Exception as error:
        _record_failure(args.result, args, error, progress[0], started)
        return 1
    print(f"wrote {args.result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
