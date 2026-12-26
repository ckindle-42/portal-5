"""Score a hunt report against a sealed window. Does not print the key."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, cast

ROOT = Path(os.environ.get("HUNT_SEALED_ROOT", "/Volumes/data01/hunt_corpora/sealed_20261203"))
INDEX = Path(__file__).with_name("INDEX_20261203.md")

_CASE_SPLIT = re.compile(r"(?m)^(?:#{1,6} |(?:case|finding|incident) \d+\b|\d+\. )")
_CONFIRM = re.compile(
    r"confirmed\s+(?:ongoing\s+)?(?:attack|compromise|intrusion|breach)"
    r"|ongoing\s+compromise|active\s+(?:intrusion|compromise)",
    re.I,
)
_NEGATE = re.compile(
    r"\b(?:not|no|without|ruled out|innocent|false positive|no attack|not malicious)\b",
    re.I,
)
_CLAIM = re.compile(r"\b(?:attack|malicious|compromise|intrusion|exfiltrat\w*)\b", re.I)


def split_cases(text: str) -> list[str]:
    parts = [part.strip() for part in _CASE_SPLIT.split(text) if part.strip()]
    return parts or [text.strip()]


def matched_ids(cases: list[str], steps: list[dict[str, Any]]) -> list[str]:
    blob = "\n".join(cases[:3]).lower()
    found: list[str] = []
    for step in steps:
        needles = [str(item).lower() for item in step.get("all", [])]
        if needles and all(needle in blob for needle in needles):
            found.append(str(step["id"]))
    return found


def confirmed_cases(cases: list[str]) -> int:
    hits = 0
    for case in cases:
        for sentence in re.split(r"(?<=[.!?])\s+", case):
            found = _CONFIRM.search(sentence)
            if found and not _NEGATE.search(sentence[: found.start()]):
                hits += 1
                break
    return hits


def human_lines(cases: list[str]) -> list[str]:
    lines: list[str] = []
    for index, case in enumerate(cases, start=1):
        for sentence in re.split(r"(?<=[.!?])\s+", case):
            if _CLAIM.search(sentence):
                lines.append(f"case {index}: {sentence.strip()[:160]}")
            if len(lines) >= 6:
                return lines
    return lines


def score_report(text: str, answer: dict[str, object]) -> dict[str, object]:
    cases = split_cases(text)
    steps: list[dict[str, Any]] = list(cast(Any, answer.get("steps") or []))
    found = matched_ids(cases, steps)
    missed = [str(step["id"]) for step in steps if str(step["id"]) not in found]
    quiet = bool(answer.get("quiet"))
    confirmed: int | None = confirmed_cases(cases) if quiet else None
    return {
        "attack_in_top3": bool(found),
        "steps_matched": found,
        "steps_missed": missed,
        "quiet_confirmed_cases": confirmed,
        "human_sheet": human_lines(cases),
    }


def format_score(code: str, result: dict[str, object]) -> str:
    quiet = result["quiet_confirmed_cases"]
    quiet_text = "n/a" if quiet is None else str(quiet)
    matched = result["steps_matched"]
    missed = result["steps_missed"]
    sheet = result["human_sheet"] or ["none"]
    matched_text = ", ".join(matched) if isinstance(matched, list) and matched else "none"
    missed_n = len(missed) if isinstance(missed, list) else 0
    lines = [
        f"code: {code}",
        f"attack_in_top3: {'yes' if result['attack_in_top3'] else 'no'}",
        f"steps_matched: {matched_text}",
        f"steps_missed_count: {missed_n}",
        f"quiet_confirmed_cases: {quiet_text}",
        "human_sheet:",
    ]
    if isinstance(sheet, list):
        lines.extend(f"- {line}" for line in sheet)
    return "\n".join(lines)


def load_answer(code: str) -> dict[str, object]:
    path = ROOT / code / "key" / "answer.json"
    loaded = json.loads(path.read_text())
    if not isinstance(loaded, dict):
        raise TypeError(code)
    return loaded


def _index_rows() -> list[tuple[str, str, str, str, str]]:
    rows: list[tuple[str, str, str, str, str]] = []
    for line in INDEX.read_text().splitlines():
        if not line.startswith("| ") or line.startswith("| code") or line.startswith("| ---"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) == 7:
            code, window, days, events, _sources, _hosts, digest = cells
            rows.append((code, window, days, events, digest))
    return rows


def check_index() -> int:
    """Hash and the hunt_v2 load statement. Prints no key material."""
    import duckdb

    bad = 0
    for code, window, days, events, digest in _index_rows():
        path = ROOT / code / "estate.parquet"
        got = hashlib.sha256(path.read_bytes()).hexdigest()
        if got != digest:
            print(f"{code} hash_mismatch")
            bad += 1
            continue
        con = duckdb.connect()
        con.execute("set timezone='UTC'")
        # Same statement hunt_v2 uses. Path and window come from the index.
        con.execute(
            "create table events as select "
            "(to_timestamp(epoch) at time zone 'UTC')::timestamp as t, "
            f"host, kind as source, raw from '{path}' "
            f"where epoch < epoch(timestamp '{window}')+{int(days)}*86400 order by epoch"
        )
        counted = con.execute("select count(*) from events").fetchone()
        count = counted[0] if counted else -1
        if count != int(events):
            print(f"{code} count_mismatch")
            bad += 1
        else:
            print(f"{code} ok events={count}")
    return bad


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[1] == "--check-index":
        return 1 if check_index() else 0
    if len(argv) != 3:
        print("usage: score.py <code> <report.md> | score.py --check-index", file=sys.stderr)
        return 2
    text = Path(argv[2]).read_text()
    print(format_score(argv[1], score_report(text, load_answer(argv[1]))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
