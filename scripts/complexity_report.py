#!/usr/bin/env python3
"""Complexity census — the measurement that gates TASK_COMPLEXITY_REDUCTION_V1.

Reports four independently-actionable pathologies, each with a hard number:

  DATA    module-level literal assignments inside .py files (data masquerading as code)
  GOD     functions over the size/branch budget
  PROSE   comment + docstring lines, and files where prose outweighs code
  INERT   unwired scripts, byte-identical file pairs, committed result blobs

Exit code is 0 in ``--report`` mode always; in ``--gate`` mode (the full census
report) it is 1 when a gated total (the four pathologies plus ``test_lines``, the
tracked test-file lines the operator rule freezes) exceeds its ceiling in
``config/complexity_budget.yaml``. ``--test-budget`` is the only complexity mode
wired into pre-push and CI: it fails on ``test_lines`` alone, because the operator
rule blocks on tests growing and on nothing else here. Ceilings carry explicit
headroom and a ``reason:`` per metric; prose and the god-function count are
reported by every run but never gated. Nothing re-stamps the file: raising a
ceiling is an operator edit recorded with a new reason, or
``--write-budget --reason "..."``.
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import math
import re
import subprocess
import sys
import tokenize
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Budgets. A function over EITHER line or branch budget is a GOD finding.
FUNC_LINE_BUDGET = 80
FUNC_BRANCH_BUDGET = 15
# A module-level literal assignment this long is data, not code.
DATA_LINE_BUDGET = 30
# Prose share above this in a file over 200 lines is a PROSE finding.
PROSE_SHARE_BUDGET = 0.35


@dataclass
class FileStats:
    path: str
    lines: int = 0
    code: int = 0
    comment: int = 0
    docstring: int = 0
    blank: int = 0
    data_lines: int = 0

    @property
    def prose(self) -> int:
        return self.comment + self.docstring

    @property
    def prose_share(self) -> float:
        return self.prose / self.lines if self.lines else 0.0


@dataclass
class Census:
    files: list[FileStats] = field(default_factory=list)
    god_funcs: list[tuple[str, str, int, int]] = field(default_factory=list)
    data_blobs: list[tuple[str, str, int]] = field(default_factory=list)
    identical: list[tuple[str, str]] = field(default_factory=list)
    unwired: list[str] = field(default_factory=list)
    blobs: list[tuple[str, int]] = field(default_factory=list)

    @property
    def totals(self) -> dict[str, int]:
        return {
            "files": len(self.files),
            "lines": sum(f.lines for f in self.files),
            "code": sum(f.code for f in self.files),
            "prose": sum(f.prose for f in self.files),
            "data_lines": sum(f.data_lines for f in self.files),
            "god_funcs": len(self.god_funcs),
            "god_lines": sum(n for _, _, n, _ in self.god_funcs),
            "data_blobs": len(self.data_blobs),
            "identical_pairs": len(self.identical),
            "unwired_scripts": len(self.unwired),
            "committed_blob_bytes": sum(b for _, b in self.blobs),
            "test_lines": sum(f.lines for f in self.files if _is_test(f.path)),
        }


def _tracked(pattern: str) -> list[str]:
    try:
        out = subprocess.run(
            ["git", "ls-files", pattern],
            cwd=REPO,
            capture_output=True,
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return []
    return [p for p in out.stdout.decode("utf-8", errors="replace").split("\n") if p]


def _branches(node: ast.AST) -> int:
    return sum(
        1
        for n in ast.walk(node)
        if isinstance(n, ast.If | ast.For | ast.While | ast.Try | ast.BoolOp | ast.ExceptHandler)
    )


def _span(node: ast.AST) -> int:
    return getattr(node, "end_lineno", node.lineno) - node.lineno + 1


def measure_file(rel: str) -> tuple[FileStats, list, list]:
    st = FileStats(path=rel)
    src = (REPO / rel).read_text(errors="replace")
    lines = src.splitlines()
    st.lines = len(lines)
    st.blank = sum(1 for line in lines if not line.strip())
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                st.comment += 1
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass

    gods: list[tuple[str, str, int, int]] = []
    blobs: list[tuple[str, str, int]] = []
    try:
        tree = ast.parse(src)
    except SyntaxError:
        st.code = st.lines - st.blank - st.comment
        return st, gods, blobs

    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            if ast.get_docstring(node, clean=False) is not None:
                st.docstring += _span(node.body[0])
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            n_lines, n_br = _span(node), _branches(node)
            if n_lines > FUNC_LINE_BUDGET or n_br > FUNC_BRANCH_BUDGET:
                gods.append((rel, node.name, n_lines, n_br))

    for node in tree.body:
        if not isinstance(node, ast.Assign | ast.AnnAssign):
            continue
        target = node.targets[0] if isinstance(node, ast.Assign) else node.target
        name = getattr(target, "id", "?")
        n_lines = _span(node)
        if n_lines > DATA_LINE_BUDGET:
            blobs.append((rel, name, n_lines))
            st.data_lines += n_lines

    st.code = max(st.lines - st.blank - st.comment - st.docstring, 0)
    return st, gods, blobs


def find_identical() -> list[tuple[str, str]]:
    """Byte-identical tracked .py pairs anywhere in the tree, not just deploy/."""
    from collections import defaultdict
    from hashlib import sha256

    by_hash: dict[str, list[str]] = defaultdict(list)
    for rel in _tracked("*.py"):
        p = REPO / rel
        if not p.is_file() or p.stat().st_size == 0:
            continue
        by_hash[sha256(p.read_bytes()).hexdigest()].append(rel)
    pairs = []
    for group in by_hash.values():
        if len(group) > 1:
            first = group[0]
            pairs.extend((first, other) for other in sorted(group[1:]))
    return sorted(pairs)


def find_unwired() -> list[str]:
    """Tracked scripts whose module name appears nowhere but their own file and wiki unit."""
    haystack_files = [
        p for p in _tracked("*") if p.endswith((".py", ".sh", ".yaml", ".yml", ".toml", ".mk"))
    ]
    # scripts/OPERATOR_TOOLS.md is the deliberate registration manifest for the
    # operator-invoked surface: naming a script there is what makes it referenced.
    if (REPO / "scripts" / "OPERATOR_TOOLS.md").exists():
        haystack_files.append("scripts/OPERATOR_TOOLS.md")
    corpus: dict[str, str] = {}
    for rel in haystack_files:
        try:
            corpus[rel] = (REPO / rel).read_text(errors="replace")
        except OSError:
            continue
    unwired = []
    for rel in sorted(set(_tracked("scripts/*.py")) | set(_tracked("scripts/**/*.py"))):
        stem = Path(rel).stem
        if stem.startswith("_"):
            continue
        hits = [
            other
            for other, text in corpus.items()
            if other != rel and (stem in text or rel in text)
        ]
        if not hits:
            unwired.append(rel)
    return sorted(unwired)


def find_blobs() -> list[tuple[str, int]]:
    """Result/data artifacts committed inside the importable package tree."""
    out = []
    for rel in _tracked("portal/*"):
        if rel.endswith((".json", ".jsonl", ".csv", ".log")):
            try:
                out.append((rel, (REPO / rel).stat().st_size))
            except OSError:
                continue
    return sorted(out, key=lambda r: -r[1])


def _is_test(rel: str) -> bool:
    """Tracked Python under tests/, or a test file inside the package tree."""
    return rel.startswith("tests/") or (rel.startswith("portal/") and "/tests/" in rel)


def run_census() -> Census:
    c = Census()
    for rel in _tracked("*.py"):
        if not (REPO / rel).is_file():
            continue
        st, gods, blobs = measure_file(rel)
        c.files.append(st)
        c.god_funcs.extend(gods)
        c.data_blobs.extend(blobs)
    c.identical = find_identical()
    c.unwired = find_unwired()
    c.blobs = find_blobs()
    return c


def render(c: Census, top: int = 15) -> str:
    t = c.totals
    out: list[str] = []
    out.append("=" * 78)
    out.append("COMPLEXITY CENSUS")
    out.append("=" * 78)
    out.append(
        f"  {t['files']} tracked .py files   {t['lines']:,} lines   "
        f"{t['code']:,} code   {t['prose']:,} prose ({100 * t['prose'] / max(t['lines'], 1):.1f}%)"
    )
    out.append("")
    out.append(
        f"DATA   {t['data_blobs']} module-level literals > {DATA_LINE_BUDGET} lines, "
        f"{t['data_lines']:,} lines total"
    )
    for rel, name, n in sorted(c.data_blobs, key=lambda r: -r[2])[:top]:
        out.append(f"       {n:>6,}  {name:<32} {rel}")
    out.append("")
    out.append(
        f"GOD    {t['god_funcs']} functions over budget "
        f"(>{FUNC_LINE_BUDGET} lines or >{FUNC_BRANCH_BUDGET} branches), "
        f"{t['god_lines']:,} lines total"
    )
    for rel, name, n, br in sorted(c.god_funcs, key=lambda r: -r[2])[:top]:
        out.append(f"       {n:>6,}L  br={br:<4} {name:<34} {rel}")
    out.append("")
    out.append(f"PROSE  files > 200 lines where prose share exceeds {PROSE_SHARE_BUDGET:.0%}")
    worst = [f for f in c.files if f.lines > 200 and f.prose_share > PROSE_SHARE_BUDGET]
    for f in sorted(worst, key=lambda f: -f.prose)[:top]:
        out.append(f"       {f.prose:>6,}p  {f.prose_share:>5.0%}  {f.code:>6,}c  {f.path}")
    out.append(f"       ({len(worst)} files over prose budget)")
    out.append("")
    out.append(
        f"INERT  {t['unwired_scripts']} unwired scripts | "
        f"{t['identical_pairs']} byte-identical .py pairs | "
        f"{t['committed_blob_bytes'] / 1e6:.1f} MB result blobs inside portal/"
    )
    for rel in c.unwired[:top]:
        out.append(f"       unwired      {rel}")
    for a, b in c.identical[:top]:
        out.append(f"       identical    {a}  ==  {b}")
    for rel, size in c.blobs[:5]:
        out.append(f"       blob {size / 1e6:>5.1f}MB  {rel}")
    out.append("=" * 78)
    return "\n".join(out)


BUDGET_PATH = REPO / "config" / "complexity_budget.yaml"

# Gated: --gate exits 1 when one of these totals exceeds its declared ceiling.
GATED_KEYS = (
    "data_lines",
    "god_lines",
    "unwired_scripts",
    "identical_pairs",
    "committed_blob_bytes",
    "test_lines",
)
# Reported: printed by --gate, never compared (B4, DESIGN_ROOTS_REFINEMENT_20261020).
REPORTED_KEYS = ("prose", "god_funcs")

# Headroom a ceiling carries over the total it was set from.
CEILING_HEADROOM = 0.05

BUDGET_USAGE = 'scripts/complexity_report.py --write-budget requires --reason "<why>"'

BUDGET_HEADER = (
    "# Complexity ceilings — operator-owned (B4: docs/DESIGN_ROOTS_REFINEMENT_20261020.md).\n"
    "# `ceilings` gate: --gate fails when a census total exceeds `value`; `reported` prints only.\n"
    "# Raising a ceiling is an operator decision: set `value` and a fresh `reason:` alongside it.\n"
    '# Rewritten only by scripts/complexity_report.py --write-budget --reason "<why>".\n'
)


def _load_budget() -> tuple[dict[str, dict], list[str]]:
    """Parse the budget file; return (declared metrics, schema problems)."""
    import yaml

    if not BUDGET_PATH.exists():
        return {}, [f"missing {BUDGET_PATH.relative_to(REPO)}"]
    raw = yaml.safe_load(BUDGET_PATH.read_text()) or {}
    if not isinstance(raw, dict):
        return {}, ["budget file is not a YAML mapping"]
    problems = [f"unknown top-level key `{k}`" for k in raw if k not in ("ceilings", "reported")]
    declared: dict[str, dict] = {}
    for section, allowed in (("ceilings", GATED_KEYS), ("reported", REPORTED_KEYS)):
        entries = raw.get(section)
        if not isinstance(entries, dict):
            problems.append(f"missing `{section}:` section")
            continue
        for name, spec in entries.items():
            if name not in allowed:
                problems.append(f"{section}: unknown metric `{name}`")
                continue
            value = spec.get("value") if isinstance(spec, dict) else None
            reason = spec.get("reason") if isinstance(spec, dict) else None
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                problems.append(f"{section}.{name}: `value` must be a non-negative integer")
            elif not isinstance(reason, str) or not reason.strip():
                problems.append(f"{section}.{name}: `reason` must be a non-empty string")
            else:
                declared[name] = {"value": value, "reason": reason.strip()}
    for name in (*GATED_KEYS, *REPORTED_KEYS):
        if name not in declared:
            problems.append(f"metric `{name}` is not declared — nothing to gate or report on")
    return declared, problems


def gate(c: Census) -> int:
    """Fail when a gated total exceeds its declared ceiling. Never raises."""
    declared, problems = _load_budget()
    if problems:
        print(
            "[complexity] GATE FAIL — config/complexity_budget.yaml is not a valid ceiling record:"
        )
        print("\n".join(f"  {p}" for p in problems))
        print("  Every metric carries a `reason:`; raise one only as an operator decision,")
        print('  or run scripts/complexity_report.py --write-budget --reason "<why>".')
        return 1
    totals = c.totals
    failures = [
        f"  {key}: {totals[key]:,} > ceiling {declared[key]['value']:,}"
        for key in GATED_KEYS
        if totals[key] > declared[key]["value"]
    ]
    if failures:
        print("[complexity] GATE FAIL — a total exceeded its ceiling:")
        print("\n".join(failures))
        print("  Raise the ceiling only as an operator decision: change its `value` and")
        print(
            '  `reason:` in config/complexity_budget.yaml, or run --write-budget --reason "<why>".'
        )
        return 1
    print("[complexity] GATE OK — totals within the declared ceilings:")
    for key in GATED_KEYS:
        value = declared[key]["value"]
        print(f"  {key}: {totals[key]:,} <= {value:,} (headroom {value - totals[key]:,})")
    reported = ", ".join(
        f"{key} {totals[key]:,} (baseline {declared[key]['value']:,})" for key in REPORTED_KEYS
    )
    print(f"reported, not gated: {reported}")
    return 0


def _budget_git(*args: str) -> list[str]:
    try:
        out = subprocess.run(
            ["git", *args], cwd=REPO, capture_output=True, text=True, check=False, timeout=60
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return out.stdout.splitlines() if out.returncode == 0 else []


_TEST_DEF = re.compile(r"^\s*(?:async\s+)?def\s+(test\w*)\s*\(")


def _test_delta(base: str) -> tuple[int, list[str]]:
    """(net test lines since `base`, test functions the change introduces)."""
    added = removed = 0
    for line in _budget_git("diff", "--numstat", base, "--", "tests", "portal"):
        parts = line.split("\t")
        if len(parts) != 3 or parts[0] == "-" or not _is_test(parts[2]):
            continue
        added, removed = added + int(parts[0]), removed + int(parts[1])
    untracked = [
        rel
        for rel in _budget_git(
            "ls-files", "--others", "--exclude-standard", "--", "tests", "portal"
        )
        if _is_test(rel) and (REPO / rel).is_file()
    ]
    for rel in untracked:
        added += len((REPO / rel).read_text(encoding="utf-8", errors="replace").splitlines())
    functions: list[str] = []
    path = ""
    for line in _budget_git("diff", "-U0", base, "--", "tests", "portal"):
        if line.startswith("+++ b/"):
            path = line[6:].strip()
        elif line.startswith("+") and (m := _TEST_DEF.match(line[1:])) and _is_test(path):
            functions.append(f"{path}:{m.group(1)}")
    for rel in untracked:
        text = (REPO / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        functions += [f"{rel}:{m.group(1)}" for m in map(_TEST_DEF.match, text) if m]
    return added - removed, functions


def test_budget(c: Census) -> int:
    """Fail when test lines rise: the one complexity rule pre-push and CI block on."""
    declared, problems = _load_budget()
    if problems:
        print("[test-budget] GATE FAIL — config/complexity_budget.yaml is not a valid record:")
        print("\n".join(f"  {p}" for p in problems))
        return 1
    total = c.totals["test_lines"]
    ceiling = declared["test_lines"]["value"]
    base = ""
    for ref in ("origin/main", "main"):
        found = _budget_git("merge-base", ref, "HEAD")
        if found:
            base = found[0].strip()
            break
    net, functions = _test_delta(base) if base else (0, [])
    failures = []
    if total > ceiling:
        failures.append(f"census {total:,} > recorded ceiling {ceiling:,}")
    if net > 0:
        failures.append(f"net +{net} test line(s) since {base[:12]}")
    if functions:
        failures.append(f"{len(functions)} new test function(s): {', '.join(functions[:5])}")
    if failures:
        print("[test-budget] FAIL — test lines must not rise (operator rule):")
        print("\n".join(f"  {f}" for f in failures))
        print("  Prove feature behaviour live instead; a test stays only as an operational guard.")
        print('  Raising a ceiling is an operator decision: --write-budget --reason "<why>".')
        return 1
    print(
        f"[test-budget] OK — census {total:,} <= ceiling {ceiling:,}, net {net:+d} vs {base[:12]}"
    )
    return 0


def write_budget(c: Census, reason: str) -> int:
    """Operator command: record current totals as ceilings (+ headroom) under `reason`."""
    import yaml

    if not reason.strip():
        print(BUDGET_USAGE, file=sys.stderr)
        return 2
    totals = c.totals
    payload = {
        "ceilings": {
            key: {
                # test_lines is a floor as well as a ceiling: the operator rule allows none.
                "value": (
                    totals[key]
                    if key == "test_lines"
                    else totals[key] + math.ceil(totals[key] * CEILING_HEADROOM)
                ),
                "reason": reason.strip(),
            }
            for key in GATED_KEYS
        },
        "reported": {
            key: {"value": totals[key], "reason": reason.strip()} for key in REPORTED_KEYS
        },
    }
    BUDGET_PATH.parent.mkdir(parents=True, exist_ok=True)
    BUDGET_PATH.write_text(
        BUDGET_HEADER + yaml.safe_dump(payload, sort_keys=False, default_flow_style=False)
    )
    shown = BUDGET_PATH.relative_to(REPO) if BUDGET_PATH.is_relative_to(REPO) else BUDGET_PATH
    print(f"[complexity] wrote ceilings to {shown} — reason: {reason}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Portal complexity census")
    ap.add_argument("--json", action="store_true", help="emit machine-readable totals")
    ap.add_argument("--gate", action="store_true", help="exit 1 if a total exceeds its ceiling")
    ap.add_argument(
        "--test-budget",
        action="store_true",
        help="exit 1 only when test_lines exceeds its ceiling (the pre-push/CI blocker)",
    )
    ap.add_argument(
        "--write-budget",
        action="store_true",
        help="operator command: record current totals as ceilings (requires --reason)",
    )
    ap.add_argument("--reason", help="why the ceilings change; required with --write-budget")
    ap.add_argument("--top", type=int, default=15, help="rows per section")
    args = ap.parse_args()

    reason = (args.reason or "").strip()
    if args.write_budget and not reason:
        print(BUDGET_USAGE, file=sys.stderr)
        return 2
    c = run_census()
    if args.write_budget:
        return write_budget(c, reason)
    if args.gate:
        return gate(c)
    if args.test_budget:
        return test_budget(c)
    if args.json:
        print(json.dumps(c.totals, indent=2, sort_keys=True))
        return 0
    print(render(c, top=args.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
