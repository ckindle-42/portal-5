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
    parser.add_argument("--sysmon-sourcetype")
    parser.add_argument("--security-sourcetype")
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
    windows_sources = args.sysmon_sourcetype or args.security_sourcetype
    if args.mode == "windows" and args.cloudtrail_sourcetype:
        parser.error("Windows mode does not accept a CloudTrail sourcetype")
    if args.mode == "cloudtrail" and windows_sources:
        parser.error("CloudTrail mode does not accept Windows sourcetypes")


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
    request = Request(
        f"{base_url}/services/search/jobs/export",
        data=urlencode(
            {
                "search": query,
                "output_mode": "json",
                "enable_lookups": "false",
            }
        ).encode(),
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


def _selected_sources(args: argparse.Namespace) -> list[str]:
    if args.mode == "windows":
        return [source for source in (args.sysmon_sourcetype, args.security_sourcetype) if source]
    return [args.cloudtrail_sourcetype] if args.cloudtrail_sourcetype else []


def _missing_sources(selected: list[str], metadata: list[dict[str, str]]) -> list[str]:
    available = {row["sourcetype"] for row in metadata}
    return [source for source in selected if source not in available]


def _has_metadata_source(metadata: list[dict[str, str]], sourcetype: str) -> bool:
    return any(row["sourcetype"] == sourcetype for row in metadata)


def _metadata_window(selected: list[str], metadata: list[dict[str, str]]) -> tuple[int, int] | None:
    rows = {row["sourcetype"]: row for row in metadata}
    try:
        starts = [int(float(rows[source]["firstTime"])) for source in selected]
        ends = [int(float(rows[source]["lastTime"])) for source in selected]
    except (KeyError, ValueError):
        return None
    return min(starts), max(ends) + 1


def _wrong_source_roles(args: argparse.Namespace) -> list[str]:
    roles = (
        (args.sysmon_sourcetype, "sysmon"),
        (args.security_sourcetype, "security"),
        (args.cloudtrail_sourcetype, "cloudtrail"),
    )
    return [source for source, role in roles if source and role not in source.casefold()]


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


def _export_source(args: argparse.Namespace, sourcetype: str, output_path: Path) -> None:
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
    missing: list[str],
    wrong_roles: list[str],
    reason: str,
) -> dict[str, Any]:
    return {
        "status": "not_covered",
        "index": args.index,
        "day": args.day,
        "window": {"start": args.start, "end": args.end},
        "metadata_sourcetypes": metadata,
        "selected_sourcetypes": _selected_sources(args),
        "missing_sourcetypes": missing,
        "wrong_role_sourcetypes": wrong_roles,
        "reason": reason,
    }


def _load_events(
    args: argparse.Namespace, work: Path, database: Path
) -> tuple[str, dict[str, str]]:
    source_output: dict[str, str] = {}
    if args.mode == "windows":
        sysmon_path = work / f"{args.day}_sysmon.json"
        security_path = work / f"{args.day}_security.json"
        if args.sysmon_sourcetype:
            _export_source(args, args.sysmon_sourcetype, sysmon_path)
        else:
            sysmon_path.touch()
        if args.security_sourcetype:
            _export_source(args, args.security_sourcetype, security_path)
        else:
            security_path.touch()
        source_output["sysmon"] = str(args.sysmon_sourcetype or "")
        source_output["security"] = str(args.security_sourcetype or "")
        load_output = _run_script("load.py", str(work), args.day, str(database))
    else:
        cloudtrail_path = work / f"{args.day}_cloudtrail.json"
        source_output["cloudtrail"] = str(args.cloudtrail_sourcetype or "")
        _export_source(args, str(args.cloudtrail_sourcetype), cloudtrail_path)
        load_output = _run_script("load_cloudtrail.py", str(cloudtrail_path), str(database))
    return load_output, source_output


def _run_pipeline(
    args: argparse.Namespace,
    metadata: list[dict[str, str]],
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
            and args.security_sourcetype
            and _has_metadata_source(metadata, "pan:traffic")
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
        return {
            "status": "complete",
            "index": args.index,
            "day": args.day,
            "mode": args.mode,
            "window": {"start": args.start, "end": args.end},
            "sigma_commit": sigma_commit,
            "metadata_sourcetypes": metadata,
            "selected_sourcetypes": source_output,
            "sigma": sigma_result,
            "steps": {
                "load": load_output,
                "sigma_score": sigma_output,
                "propagate": propagation_result,
            },
        }


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    _validate(args, parser)
    try:
        _check_result_slot(args.index, args.result)
        metadata = _metadata_sourcetypes(args)
        selected = _selected_sources(args)
        missing = _missing_sources(selected, metadata)
        wrong_roles = _wrong_source_roles(args)
        if not selected or missing or wrong_roles:
            reason = (
                "no source selected"
                if not selected
                else "selected source absent from metadata or outside its registered role"
            )
            _write_result(
                args.result,
                _not_covered_result(args, metadata, missing, wrong_roles, reason),
            )
            print(f"not covered: metadata_sourcetypes={len(metadata)}")
            return 0
        if args.index in SEALED_INDICES:
            window = _metadata_window(selected, metadata)
            if window is None:
                _write_result(
                    args.result,
                    _not_covered_result(
                        args,
                        metadata,
                        missing,
                        wrong_roles,
                        "selected metadata lacks numeric firstTime/lastTime",
                    ),
                )
                print("not covered: selected metadata has no full time span")
                return 0
            args.start, args.end = window
        rules_dir, sigma_commit = _verify_sigma_pin(args.sigma_root)
        result = _run_pipeline(args, metadata, rules_dir, sigma_commit)
        _write_result(args.result, result)
    except Exception as error:
        print(f"baseline_rba: {error}", file=sys.stderr)
        return 1
    print(f"wrote {args.result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
