"""Run the preserved baseline once against a declared Splunk window."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

MODULE_DIR = Path(__file__).resolve().parent
REPO_ROOT = MODULE_DIR.parents[4]
SEALED_INDICES = frozenset({"hb_ait_wheeler", "hb_cloudobs_aws", "botsv1", "hb_kyoushi_s1"})


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", required=True)
    parser.add_argument("--day", required=True)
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
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.day):
        parser.error("--day must be a plain filename component")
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


def _check_result_slot(index: str, result: Path) -> None:
    if result.exists():
        raise FileExistsError(f"result already exists: {result}")
    if index in SEALED_INDICES:
        canonical = REPO_ROOT / "results" / "baseline_rba" / "sealed" / f"{index}.json"
        if result.resolve() != canonical.resolve():
            raise ValueError(f"sealed result path must be {canonical}")
        if canonical.exists():
            raise FileExistsError(f"sealed set already has a result: {canonical}")


def _request(query: str, args: argparse.Namespace) -> tuple[Request, ssl.SSLContext | None]:
    base_url = os.environ["LAB_SPLUNK_URL"].rstrip("/")
    user = os.environ["LAB_SPLUNK_USER"]
    password = os.environ["LAB_SPLUNK_PASSWORD"]
    credentials = base64.b64encode(f"{user}:{password}".encode()).decode()
    parameters = {
        "search": query,
        "output_mode": "json",
    }
    if args.start is not None and args.end is not None:
        parameters["earliest_time"] = str(args.start)
        parameters["latest_time"] = str(args.end)
    request = Request(
        f"{base_url}/services/search/jobs/export",
        data=urlencode(parameters).encode(),
        headers={"Authorization": f"Basic {credentials}"},
    )
    context = ssl._create_unverified_context() if base_url.startswith("https:") else None
    return request, context


def _splunk_request(query: str, args: argparse.Namespace) -> bytes:
    request, context = _request(query, args)
    with urlopen(request, timeout=900, context=context) as response:
        return bytes(response.read())


def _metadata_sourcetypes(args: argparse.Namespace) -> list[dict[str, str]]:
    query = f"| metadata type=sourcetypes index={args.index}"
    rows: dict[str, dict[str, str]] = {}
    for line in _splunk_request(query, args).splitlines():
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
    for line in _splunk_request(query, args).splitlines():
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
    request, context = _request(query, args)
    with (
        urlopen(request, timeout=900, context=context) as response,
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
    request, context = _request(query, args)
    with (
        urlopen(request, timeout=900, context=context) as response,
        output_path.open("wb") as output,
    ):
        shutil.copyfileobj(response, output, length=1024 * 1024)


def _run_script(name: str, *args: str) -> str:
    completed = subprocess.run(
        [sys.executable, str(MODULE_DIR / name), *args],
        capture_output=True,
        text=True,
        check=False,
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
    args: argparse.Namespace, work: Path, database: Path
) -> tuple[str, dict[str, str]]:
    source_output: dict[str, str] = {}
    if args.mode == "windows":
        sysmon_path = work / f"{args.day}_sysmon.json"
        security_path = work / f"{args.day}_security.json"
        if args.sysmon_source:
            _export_source(args, args.sysmon_source, sysmon_path)
        else:
            sysmon_path.touch()
        if args.security_source:
            _export_source(args, args.security_source, security_path)
        else:
            security_path.touch()
        source_output["sysmon"] = str(args.sysmon_source or "")
        source_output["security"] = str(args.security_source or "")
        load_output = _run_script("load.py", str(work), args.day, str(database))
    else:
        cloudtrail_path = work / f"{args.day}_cloudtrail.json"
        source_output["cloudtrail"] = str(args.cloudtrail_sourcetype or "")
        _export_sourcetype(args, str(args.cloudtrail_sourcetype), cloudtrail_path)
        load_output = _run_script("load_cloudtrail.py", str(cloudtrail_path), str(database))
    return load_output, source_output


def _run_pipeline(
    args: argparse.Namespace,
    metadata: list[dict[str, str]],
    metadata_sourcetypes: list[dict[str, str]],
    rules_dir: Path,
    sigma_commit: str,
) -> dict[str, Any]:
    scratch = REPO_ROOT / "coding_task" / "scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="baseline_rba_", dir=scratch) as temp:
        work = Path(temp)
        database = work / "events.sqlite"
        sigma_path = work / "sigma.json"
        load_output, source_output = _load_events(args, work, database)
        sigma_output = _run_script("run_sigma.py", str(rules_dir), str(database), str(sigma_path))
        sigma_result = json.loads(sigma_path.read_text(encoding="utf-8"))
        if (
            args.mode == "windows"
            and args.security_source
            and _has_metadata_sourcetype(metadata_sourcetypes, "pan:traffic")
        ):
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
            )
            propagation_result: dict[str, Any] = {
                "status": "complete" if propagation.returncode == 0 else "failed",
                "returncode": propagation.returncode,
                "stdout": propagation.stdout,
                "stderr": propagation.stderr,
            }
        elif args.mode == "windows":
            propagation_result = {
                "status": "not_covered",
                "reason": "requires selected Windows Security and metadata sourcetype pan:traffic",
            }
        else:
            propagation_result = {
                "status": "not_applicable",
                "reason": "CloudTrail mode has no preserved host-to-IP propagation path",
            }
        result: dict[str, Any] = {
            "status": "complete",
            "index": args.index,
            "day": args.day,
            "mode": args.mode,
            "window": {"start": args.start, "end": args.end},
            "sigma_commit": sigma_commit,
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


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    _validate(args, parser)
    try:
        _check_result_slot(args.index, args.result)
        metadata_sourcetypes = _metadata_sourcetypes(args)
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
        rules_dir, sigma_commit = _verify_sigma_pin(args.sigma_root)
        result = _run_pipeline(args, metadata, metadata_sourcetypes, rules_dir, sigma_commit)
        _write_result(args.result, result)
    except Exception as error:
        print(f"baseline_rba: {error}", file=sys.stderr)
        return 1
    print(f"wrote {args.result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
