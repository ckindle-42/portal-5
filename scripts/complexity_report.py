#!/usr/bin/env python3
"""Complexity census — the measurement that gates TASK_COMPLEXITY_REDUCTION_V1.

Reports four independently-actionable pathologies, each with a hard number:

  DATA    module-level literal assignments inside .py files (data masquerading as code)
  GOD     functions over the size/branch budget
  PROSE   comment + docstring lines, and files where prose outweighs code
  INERT   unwired scripts, byte-identical file pairs, committed result blobs

Test lines include conventional test paths and AST spans that fake Portal providers anywhere.
Model workloads in live/wfe/graded/ and live/fixtures/ remain data.

Exit code is 0 in ``--report`` mode always; in ``--gate`` mode (the full census
report) it is 1 when a gated total (the four pathologies or the test-line ratio)
exceeds its ceiling in ``config/complexity_budget.yaml``. ``--test-budget`` is the
only complexity mode wired into pre-push and CI: it fails when test_lines /
tracked_lines rises above the recorded ratio ratchet (operator rule, 2026-12-06:
tests are capped at 5% of tracked lines) and only notes a fallen ratio, never
writing; ``--test-budget --lower-ratchet`` records that fall. Ceilings carry a
``reason:`` per metric; prose and the god-function count are reported by every
run but never gated. Raising a ceiling is an operator edit, or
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
from typing import Any

REPO = Path(__file__).resolve().parent.parent

# Budgets. A function over EITHER line or branch budget is a GOD finding.
FUNC_LINE_BUDGET = 80
FUNC_BRANCH_BUDGET = 15
# A module-level literal assignment this long is data, not code.
DATA_LINE_BUDGET = 30
# Prose share above this in a file over 200 lines is a PROSE finding.
PROSE_SHARE_BUDGET = 0.35
# Operator rule (2026-12-06): tests <= 5% of tracked lines; the ratchet falls with the ratio.
TEST_RATIO_CAP_BP = 500
RATCHET_METRIC = "test_ratio_bp"
_RATCHET_ENTRY = re.compile(r"(?m)(^[ \t]*test_ratio_bp:[ \t]*\n(?:[ \t]+[^\n]*(?:\n|$))+)")


@dataclass
class FileStats:
    path: str
    lines: int = 0
    test_lines: int = 0
    test_reason: str = ""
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
        test_lines = sum(f.test_lines for f in self.files)
        lines = sum(f.lines for f in self.files)
        return {
            "files": len(self.files),
            "lines": lines,
            "code": sum(f.code for f in self.files),
            "prose": sum(f.prose for f in self.files),
            "data_lines": sum(f.data_lines for f in self.files),
            "god_funcs": len(self.god_funcs),
            "god_lines": sum(n for _, _, n, _ in self.god_funcs),
            "data_blobs": len(self.data_blobs),
            "identical_pairs": len(self.identical),
            "unwired_scripts": len(self.unwired),
            "committed_blob_bytes": sum(b for _, b in self.blobs),
            "test_lines": test_lines,
            RATCHET_METRIC: _ratio_bp(test_lines, lines),
        }


def _ratio_bp(test_lines: int, tracked_lines: int) -> int:
    """Test lines as basis points of tracked lines, rounded down so a pass never overstates."""
    if tracked_lines <= 0:
        return 0
    return (10_000 * test_lines) // tracked_lines


def _pct(bp: int) -> str:
    return f"{bp / 100:.2f}%"


def _ratio_line(totals: dict[str, int], ratchet: int | None) -> str:
    return (
        f"test ratio {_pct(totals[RATCHET_METRIC])} "
        f"({totals['test_lines']:,} test / {totals['lines']:,} tracked .py lines), "
        f"ratchet {_pct(ratchet) if ratchet is not None else 'unset'}, "
        f"cap {_pct(TEST_RATIO_CAP_BP)}"
    )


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
    lineno = int(getattr(node, "lineno", 0))
    return int(getattr(node, "end_lineno", lineno)) - lineno + 1


def measure_file(
    rel: str,
) -> tuple[FileStats, list[tuple[str, str, int, int]], list[tuple[str, str, int]]]:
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
        _set_test_lines(st, rel, None)
        return st, gods, blobs

    _set_test_lines(st, rel, tree)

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
    pairs: list[tuple[str, str]] = []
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


_MODEL_WORKLOAD_ROOTS = ("live/wfe/graded/", "live/fixtures/")
_FAKE_WORDS = {"fake", "mock", "stub", "canned", "dummy"}
_PROVIDER_WORDS = {
    "backend",
    "client",
    "connector",
    "dispatch",
    "engine",
    "mcp",
    "model",
    "notice",
    "ollama",
    "omlx",
    "pipeline",
    "service",
    "sink",
    "tool",
    "notices",
}


def _words(name: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return set(re.findall(r"[a-z0-9]+", spaced.lower()))


def _fake_provider_name(name: str) -> bool:
    words = _words(name)
    return bool(words & _FAKE_WORDS) and bool(words & _PROVIDER_WORDS)


def _node_lines(node: ast.AST) -> set[int]:
    start = getattr(node, "lineno", None)
    end = getattr(node, "end_lineno", start)
    return set(range(start, end + 1)) if start and end else set()


def _set_test_lines(st: FileStats, rel: str, tree: ast.AST | None) -> None:
    if _is_test(rel):
        st.test_lines = st.lines
        st.test_reason = "under tests/"
    elif tree is not None and not _is_model_workload(rel):
        lines, reason = _synthetic_test_lines(tree)
        st.test_lines = len(lines)
        st.test_reason = reason


def _parent_map(nodes: list[ast.AST]) -> dict[ast.AST, ast.AST]:
    parent: dict[ast.AST, ast.AST] = {}
    for node in nodes:
        for child in ast.iter_child_nodes(node):
            parent[child] = node
    return parent


def _fake_import_and_class_lines(nodes: list[ast.AST]) -> tuple[set[int], set[str]]:
    lines: set[int] = set()
    reasons: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.Import):
            fake_import = any(_fake_provider_name(alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            fake_import = _fake_provider_name(node.module or "") or any(
                _fake_provider_name(alias.name) for alias in node.names
            )
        else:
            fake_import = False
        if fake_import:
            lines.update(_node_lines(node))
            reasons.add("imports a fake Portal provider")
        if isinstance(node, ast.ClassDef) and (
            _fake_provider_name(node.name)
            or any(_fake_provider_name(_call_name(base)) for base in node.bases)
        ):
            lines.update(_node_lines(node))
            reasons.add(f"defines {node.name}")
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and _fake_provider_name(
            node.name
        ):
            lines.update(_node_lines(node))
            reasons.add(f"defines {node.name}")
    return lines, reasons


def _http_trap_lines(nodes: list[ast.AST], parent: dict[ast.AST, ast.AST]) -> set[int]:
    strings = [
        node.value
        for node in nodes
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    trap_classes = [
        node
        for node in nodes
        if isinstance(node, ast.ClassDef)
        and "trap" in _words(node.name)
        and any("BaseHTTPRequestHandler" in _call_name(base) for base in node.bases)
    ]
    has_trap = bool(
        trap_classes
        and any(
            isinstance(node, ast.Call) and _call_name(node.func).endswith("HTTPServer")
            for node in nodes
        )
        and any("PIPELINE_BASE" in value or "OLLAMA_BASE" in value for value in strings)
    )
    if not has_trap:
        return set()
    lines = set().union(*(_node_lines(node) for node in trap_classes))
    for node in nodes:
        if isinstance(node, ast.Call) and _call_name(node.func).endswith("HTTPServer"):
            lines.update(_node_lines(_scope(node, parent)))
    return lines


def _fake_api_server_lines(nodes: list[ast.AST]) -> set[int]:
    strings = [
        node.value
        for node in nodes
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    is_server = any(
        isinstance(node, ast.Call) and _call_name(node.func).endswith("FastAPI") for node in nodes
    ) and any("0.0.0-fake" in value or "chatcmpl-fake" in value for value in strings)
    if not is_server:
        return set()
    return set(range(1, max((getattr(node, "end_lineno", 0) or 0) for node in nodes) + 1))


def _provider_call_lines(
    nodes: list[ast.AST], parent: dict[ast.AST, ast.AST]
) -> tuple[set[int], set[str]]:
    lines: set[int] = set()
    reasons: set[str] = set()
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        call = _call_name(node.func)
        if (
            call == "type"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and _fake_provider_name(node.args[0].value)
        ):
            lines.update(_node_lines(_scope(node, parent)))
            reasons.add(f"constructs {node.args[0].value}")
            continue
        args_text = " ".join(ast.unparse(arg) for arg in node.args)
        keywords_text = " ".join(
            f"{kw.arg}={ast.unparse(kw.value)}" for kw in node.keywords if kw.arg
        )
        if _fake_provider_name(call):
            lines.update(_node_lines(_scope(node, parent)))
            reasons.add(f"calls {call}")
            continue
        if call.rsplit(".", 1)[-1] == "MockTransport":
            lines.update(_node_lines(_scope(node, parent)))
            reasons.add("uses a mocked HTTP transport")
            continue
        if call.rsplit(".", 1)[-1] not in {
            "patch",
            "Mock",
            "MagicMock",
            "AsyncMock",
        } and not call.endswith("patch.object"):
            continue
        target = f"{args_text} {keywords_text}"
        target_words = _words(target)
        network_mock = "urlopen" in target_words or "mocktransport" in target_words
        if not (target_words & _PROVIDER_WORDS or network_mock):
            continue
        lines.update(_node_lines(_scope(node, parent)))
        reasons.add("mocks a Portal service, engine, or tool call")
    return lines, reasons


def _synthetic_test_lines(tree: ast.AST) -> tuple[set[int], str]:
    """Count code that constructs or calls fake Portal service surfaces."""
    nodes = list(ast.walk(tree))
    parent = _parent_map(nodes)
    names, reasons = _fake_import_and_class_lines(nodes)
    traps = _http_trap_lines(nodes, parent)
    fake_server = _fake_api_server_lines(nodes)
    lines = names | traps | fake_server
    calls, call_reasons = _provider_call_lines(nodes, parent)
    lines.update(calls)
    reasons.update(call_reasons)
    if traps:
        reasons.add("runs a local HTTP trap for engine URLs")
    if fake_server:
        reasons.add("serves canned engine API responses")

    return lines, "; ".join(sorted(reasons))


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_call_name(node.value)}.{node.attr}"
    return ""


def _scope(node: ast.AST, parent: dict[ast.AST, ast.AST]) -> ast.AST:
    current = node
    while current in parent:
        current = parent[current]
        if isinstance(current, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            return current
    return node


def _is_model_workload(rel: str) -> bool:
    """Keep model-fix inputs out of the synthetic-code census."""
    return rel.startswith(_MODEL_WORKLOAD_ROOTS)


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
    declared, _ = _load_budget()
    ratchet = declared.get(RATCHET_METRIC, {}).get("value")
    out.append(f"TEST   {_ratio_line(t, ratchet)}")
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
)
# Reported: printed by --gate, never compared (B4, DESIGN_ROOTS_REFINEMENT_20261020).
REPORTED_KEYS = ("prose", "god_funcs")

# Headroom a ceiling carries over the total it was set from.
CEILING_HEADROOM = 0.05

BUDGET_USAGE = 'scripts/complexity_report.py --write-budget requires --reason "<why>"'

BUDGET_HEADER = (
    "# Complexity ceilings — operator-owned (B4: docs/DESIGN_ROOTS_REFINEMENT_20261020.md).\n"
    "# `ceilings` gate: --gate fails when a census total exceeds `value`; `reported` prints only.\n"
    "# `ratchet.test_ratio_bp` gates test_lines/tracked_lines (census .py lines), floor 5%.\n"
    "# Raising a ceiling is an operator decision: set `value` and a fresh `reason:` alongside it.\n"
    '# Rewritten only by --write-budget --reason "<why>", or by --test-budget --lower-ratchet.\n'
)


def _load_budget() -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Parse the budget file; return (declared metrics, schema problems)."""
    import yaml

    if not BUDGET_PATH.exists():
        return {}, [f"missing {BUDGET_PATH.relative_to(REPO)}"]
    raw = yaml.safe_load(BUDGET_PATH.read_text()) or {}
    if not isinstance(raw, dict):
        return {}, ["budget file is not a YAML mapping"]
    problems = [
        f"unknown top-level key `{k}`" for k in raw if k not in ("ceilings", "ratchet", "reported")
    ]
    declared: dict[str, dict[str, Any]] = {}
    for section, allowed in (
        ("ceilings", GATED_KEYS),
        ("ratchet", (RATCHET_METRIC,)),
        ("reported", REPORTED_KEYS),
    ):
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
            elif name == RATCHET_METRIC and value > 10_000:
                problems.append(f"{section}.{name}: `value` is basis points (max 10000)")
            elif not isinstance(reason, str) or not reason.strip():
                problems.append(f"{section}.{name}: `reason` must be a non-empty string")
            else:
                declared[name] = {"value": value, "reason": reason.strip()}
    for name in (*GATED_KEYS, RATCHET_METRIC, *REPORTED_KEYS):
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
    if totals[RATCHET_METRIC] > declared[RATCHET_METRIC]["value"]:
        failures.append(
            f"  {_ratio_line(totals, declared[RATCHET_METRIC]['value'])} (above ratchet)"
        )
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
    print(f"  {_ratio_line(totals, declared[RATCHET_METRIC]['value'])}")
    reported = ", ".join(
        f"{key} {totals[key]:,} (baseline {declared[key]['value']:,})" for key in REPORTED_KEYS
    )
    print(f"reported, not gated: {reported}")
    return 0


def test_budget(c: Census, lower: bool = False) -> int:
    """Fail when the test ratio rises above its ratchet; record a fall only when asked."""
    declared, problems = _load_budget()
    if problems:
        print("[test-budget] GATE FAIL — config/complexity_budget.yaml is not a valid record:")
        print("\n".join(f"  {p}" for p in problems))
        return 1
    totals = c.totals
    ratio = totals[RATCHET_METRIC]
    ratchet = declared[RATCHET_METRIC]["value"]
    synthetic = [f for f in c.files if f.test_lines and not _is_test(f.path)]
    if synthetic:
        print("[test-budget] synthetic Portal surfaces counted by imports/calls:")
        for f in sorted(synthetic, key=lambda item: item.path):
            print(f"  {f.test_lines:>6,}  {f.path} — {f.test_reason}")
    if ratio > ratchet:
        print("[test-budget] FAIL — the test-line ratio rose above the recorded ratchet:")
        print(f"  {_ratio_line(totals, ratchet)}")
        print("  Prove feature behaviour live instead; a test stays only as an operational guard.")
        print("  Lower the ratio by deleting tests, never by raising the ratchet.")
        return 1
    print(f"[test-budget] OK — {_ratio_line(totals, ratchet)}")
    # The cap is the ratchet's floor, so the ratchet can only fall while it sits above it.
    target = max(ratio, TEST_RATIO_CAP_BP)
    if target >= ratchet:
        return 0
    if not lower:
        print(
            f"[test-budget] NOTE — ratio fell to {_pct(ratio)}, ratchet {_pct(ratchet)}; "
            "nothing written. Record it with --test-budget --lower-ratchet."
        )
        return 0
    lowered = _lower_ratchet(ratio)
    if lowered:
        print(
            f"[test-budget] ratchet lowered {_pct(lowered[0])} -> {_pct(lowered[1])} in "
            "config/complexity_budget.yaml — commit it"
        )
    return 0


def _lower_ratchet(ratio_bp: int) -> tuple[int, int] | None:
    """Rewrite the recorded ratchet down to the measured ratio (floor: the 5% cap)."""
    import yaml

    target = max(ratio_bp, TEST_RATIO_CAP_BP)
    text = BUDGET_PATH.read_text()
    raw = yaml.safe_load(text) or {}
    entry = (raw.get("ratchet") or {}).get(RATCHET_METRIC)
    if not isinstance(entry, dict) or not isinstance(entry.get("value"), int):
        return None
    if entry["value"] <= target:
        return None
    old = entry["value"]
    match = _RATCHET_ENTRY.search(text)
    if not match:
        return None
    block = re.sub(
        r"(?m)^([ \t]+)value:[ \t]*\d+[ \t]*$", rf"\g<1>value: {target}", match.group(1), count=1
    )
    reason = f'"auto-lowered by --test-budget: ratio {_pct(target)}; cap {_pct(TEST_RATIO_CAP_BP)}"'
    block = re.sub(r"(?m)^([ \t]+)reason:.*$", rf"\g<1>reason: {reason}", block, count=1)
    updated = text[: match.start(1)] + block + text[match.end(1) :]
    try:
        BUDGET_PATH.write_text(updated)
    except OSError:
        return None
    return old, target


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
                "value": totals[key] + math.ceil(totals[key] * CEILING_HEADROOM),
                "reason": reason.strip(),
            }
            for key in GATED_KEYS
        },
        "ratchet": {
            RATCHET_METRIC: {
                "value": max(totals[RATCHET_METRIC], TEST_RATIO_CAP_BP),
                "reason": reason.strip(),
            }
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
        help="exit 1 when the test ratio rises above its ratchet (the pre-push/CI blocker)",
    )
    ap.add_argument(
        "--lower-ratchet",
        action="store_true",
        help="with --test-budget: record the measured ratio when it fell below the ratchet",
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
    if args.lower_ratchet and not args.test_budget:
        print("--lower-ratchet is only valid with --test-budget", file=sys.stderr)
        return 2
    c = run_census()
    if args.write_budget:
        return write_budget(c, reason)
    if args.gate:
        return gate(c)
    if args.test_budget:
        return test_budget(c, lower=args.lower_ratchet)
    if args.json:
        print(json.dumps(c.totals, indent=2, sort_keys=True))
        return 0
    print(render(c, top=args.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
