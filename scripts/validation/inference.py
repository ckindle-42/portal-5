"""Inference-family checks: import surface, pipeline assembly, hint validation,
lifespan, CLI introspection, the fleet fallback rule, the MTP intake rule, and
the unit-test suite gate."""

from __future__ import annotations

import asyncio
import importlib
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from portal.platform.uv_tool import find_uv, uv_argv

from ._shared import REPO_ROOT, module_getattr
from .registry import register


@register("imports", "A. python imports", order=0)
def check_imports() -> tuple[str, str, list[dict[str, Any]]]:
    """A. Every public package imports cleanly."""
    modules = [
        "portal.platform.inference.router_pipe",
        "portal.platform.inference.router.app",
        "portal.platform.inference.router.lifespan",
        "portal.platform.inference.router.handlers",
        "portal.platform.inference.router.routing",
        "portal.platform.inference.router.streaming",
        "portal.platform.inference.router.workspaces",
        "portal.platform.inference.router.auth",
        "portal.platform.inference.router.validation",
        "portal.platform.inference.router.preinject",
        "portal.platform.inference.router.non_streaming",
        "portal.platform.inference.config",
        "portal.platform.inference.cli",
        "portal.platform.inference.cli.models",
        "portal.platform.inference.cli.workspace",
        "portal.platform.inference.cli.config",
        "portal.platform.inference.cli.sync",
        "portal.platform.inference.cli.smoke",
        "portal.platform.inference.cli.update",
        "portal.platform.inference.cluster_backends",
        "portal.platform.inference.tool_registry",
    ]
    subs = []
    failed = 0
    for m in modules:
        try:
            importlib.import_module(m)
            subs.append({"name": m, "status": "PASS"})
        except Exception as e:
            subs.append({"name": m, "status": "FAIL", "detail": f"{type(e).__name__}: {e}"})
            failed += 1
    if failed:
        return "FAIL", f"{failed}/{len(modules)} modules failed to import", subs
    return "PASS", f"{len(modules)} modules import cleanly", subs


@register("pipeline_assembles", "B. pipeline assembles", order=1)
def check_pipeline_assembles() -> tuple[str, str, list[dict[str, Any]]]:
    """B. FastAPI app instantiates with all expected routes."""
    import portal.platform.inference.router_pipe as router_pipe

    app = module_getattr(router_pipe, "app")

    expected_routes = {
        ("/health", "GET"),
        ("/health/all", "GET"),
        ("/metrics", "GET"),
        ("/admin/refresh-tools", "POST"),
        ("/ollama/api/chat", "POST"),
        ("/ollama/api/generate", "POST"),
        ("/ollama/api/embed", "POST"),
        ("/ollama/api/show", "POST"),
        ("/ollama/api/ps", "GET"),
        ("/ollama/api/tags", "GET"),
        ("/notifications/test", "POST"),
        ("/v1/models", "GET"),
        ("/v1/tools", "GET"),
        ("/v1/backends", "GET"),
        ("/v1/chat/completions", "POST"),
        ("/v1/embeddings", "POST"),
        ("/v1/messages", "POST"),
        ("/v1/trace", "GET"),
        ("/v1/trace/{correlation_id}", "GET"),
    }
    actual_routes = set()
    for r in app.routes:
        if hasattr(r, "methods"):
            for method in r.methods:
                if method != "HEAD":
                    actual_routes.add((r.path, method))

    missing = expected_routes - actual_routes
    if missing:
        return "FAIL", f"missing routes: {missing}", []
    return "PASS", f"FastAPI app + all {len(expected_routes)} required routes registered", []


@register("hint_validator", "E. hint validator", order=4)
def check_hint_validator() -> tuple[str, str, list[dict[str, Any]]]:
    """E. _validate_workspace_hints returns 0 errors."""
    try:
        from portal.platform.inference.cluster_backends import BackendRegistry
        from portal.platform.inference.router.validation import _validate_workspace_hints
    except ImportError as e:
        return "FAIL", f"import: {e}", []

    backends_yaml = REPO_ROOT / "config" / "backends.yaml"
    # BackendRegistry uses a direct constructor with config_path kwarg
    registry = BackendRegistry(config_path=str(backends_yaml))
    errors = _validate_workspace_hints(registry)
    if errors:
        sample = errors[:3]
        return "FAIL", f"{len(errors)} hint(s) failed: {sample}", []
    return "PASS", "every workspace.model_hint resolves to a backend model", []


@register("lifespan", "F. lifespan startup", order=5)
def check_lifespan() -> tuple[str, str, list[dict[str, Any]]]:
    """F. FastAPI lifespan starts and stops cleanly."""
    import portal.platform.inference.router_pipe as router_pipe

    app = module_getattr(router_pipe, "app")
    lifespan = module_getattr(router_pipe, "lifespan")

    async def _run() -> tuple[bool, str | None]:
        try:
            async with lifespan(app):
                pass
            return True, None
        except Exception as e:
            return False, repr(e)

    ok, err = asyncio.run(_run())
    if not ok:
        return "FAIL", f"lifespan raised: {err}", []
    return "PASS", "lifespan enter + exit clean", []


@register("cli", "G. CLI introspection", order=6)
def check_cli_introspection() -> tuple[str, str, list[dict[str, Any]]]:
    """G. The portal CLI's help + introspection commands work."""
    subs = []
    failed = 0
    commands = [
        ["--help"],
        ["config", "show"],
        ["models", "list", "--include-retired"],
        ["models", "validate"],
    ]
    for cmd in commands:
        result = subprocess.run(
            [sys.executable, "-m", "portal.platform.inference.cli", *cmd],
            capture_output=True,
            text=True,
            timeout=15,
            cwd=str(REPO_ROOT),
        )
        ok = result.returncode == 0
        # `models validate` is allowed to exit non-zero IF the data has
        # orphan hints — but for a healthy system it should be 0.
        name = "portal " + " ".join(cmd)
        if ok:
            subs.append({"name": name, "status": "PASS"})
        else:
            err_summary = (result.stderr.strip() or result.stdout.strip())[:120]
            subs.append(
                {"name": name, "status": "FAIL", "detail": f"rc={result.returncode}: {err_summary}"}
            )
            failed += 1
    if failed:
        return "FAIL", f"{failed}/{len(commands)} CLI commands failed", subs
    return "PASS", f"all {len(commands)} CLI invocations rc=0", subs


# H budget. Measured 2026-10-21 (M4 Pro, quiet, full extras): 3637 passed +
# 116 skipped in 166s serial; the same-day incident this replaces measured
# ~335s on a busier host (2x variance). 3x the quiet measurement absorbs both
# without letting a hung suite stall validate_system indefinitely. If this
# fires, re-measure with `uv run pytest tests/unit -q --durations=20` and
# re-derive, don't just raise it.
_UNIT_SUITE_BUDGET_S = 500


@register("unit_tests", "H. unit test suite", order=7)
def check_unit_tests(*, skip_env_only: bool = True) -> tuple[str, str, list[dict[str, Any]]]:
    """H. Run pytest tests/unit (optionally excluding environment-only files).

    Runs pytest under the project venv, not ``sys.executable``: validate_system.py
    is commonly launched as bare ``python3``, which on dev Macs resolves to a
    Homebrew interpreter whose site-packages (numpy C-extensions etc.) are built
    for a different Python minor — the suite then dies at collection with an
    ABI ImportError that has nothing to do with the code under test. The repo's
    ``.venv`` (or ``uv run``) is the only interpreter guaranteed to match how
    the tests are actually developed and how CI runs them.

    Skips (PASS) when the pre-commit hook already passed this tree and the tree is clean.
    """

    gp = subprocess.run(
        ["git", "rev-parse", "--git-path", "portal5_unit_pass"],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=str(REPO_ROOT),
    )
    marker = REPO_ROOT / gp.stdout.strip() if gp.returncode == 0 else None
    if marker is not None and marker.exists():
        recorded = marker.read_text(encoding="utf-8").strip()
        tree = subprocess.run(
            ["git", "rev-parse", "HEAD^{tree}"],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(REPO_ROOT),
        )
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(REPO_ROOT),
        )
        if tree.returncode == 0 and tree.stdout.strip() == recorded and not status.stdout.strip():
            return "PASS", f"tests/unit already passed for tree {recorded}", []

    venv_py = REPO_ROOT / ".venv" / "bin" / "python"
    if venv_py.exists():
        base = [str(venv_py), "-m", "pytest"]
    elif find_uv():
        base = uv_argv("run", "--quiet", "pytest")
    else:
        base = [sys.executable, "-m", "pytest"]
    args = [*base, "tests/unit", "-q", "--tb=no"]
    if skip_env_only:
        # Env-only failures on the M4 Pro Mac Mini may differ — these ignores
        # match the audit container; tune per local env.
        args += [
            "--ignore=tests/unit/test_proxmox_mcp.py",
            "--ignore=tests/unit/test_transcribe_diarize.py",
        ]
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=_UNIT_SUITE_BUDGET_S,
            cwd=str(REPO_ROOT),
        )
    except subprocess.TimeoutExpired:
        return (
            "FAIL",
            f"tests/unit exceeded the {_UNIT_SUITE_BUDGET_S}s budget — "
            "profile with: uv run pytest tests/unit -q --durations=20",
            [],
        )
    # Parse the summary line ("= N failed, N passed, ... =")
    summary_line = ""
    for line in result.stdout.splitlines()[::-1]:
        if "passed" in line or "failed" in line:
            summary_line = line.strip("= ")
            break
    if result.returncode == 0:
        return "PASS", summary_line or "pytest rc=0", []
    return "FAIL", f"rc={result.returncode}: {summary_line}", []


@register(
    "trace_never_routes",
    "HI. turn trace is read-only telemetry (Ground Rule 4)",
    order=200,
)
def check_trace_never_routes() -> tuple[str, str, list[dict[str, Any]]]:
    """HI. The trace read surface is confined to its own module and the endpoints.

    Ground Rule 4 keeps conversation state out of routing. The trace store is
    the closest thing the pipeline has to per-turn state, so the guard is
    mechanical rather than a comment: `read_trace` and `recent_traces` may
    appear only in `router/trace.py` (where they are defined), in
    `router/handlers.py` (the two operator endpoints), and under `tests/`.
    A read anywhere else would mean a decision path is consulting the trace.
    """
    allowed = {
        "portal/platform/inference/router/trace.py",
        "portal/platform/inference/router/handlers.py",
    }
    offenders: list[dict[str, Any]] = []
    for path in REPO_ROOT.glob("portal/**/*.py"):
        rel = path.relative_to(REPO_ROOT).as_posix()
        if rel in allowed:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for symbol in ("read_trace", "recent_traces"):
            if symbol in text:
                offenders.append({"file": rel, "symbol": symbol})
    if offenders:
        return ("FAIL", "trace read surface reached a non-endpoint module", offenders)
    return ("PASS", "trace reads confined to trace.py + the /v1/trace endpoints", [])


# ── Fleet fallback rule (operator, 2026-10-28) ────────────────────────────────
# One oMLX checkpoint + one Ollama GGUF fallback per model family; extra quant
# variants are bloat unless the entry carries keep_reason:. WARN-only while the
# consolidation is in progress.
# Derived tags bake a window, a temperature (-t0p0) or a role (-agentic, -hunt) over one
# weights file; none of those is a second GGUF.
_CTX_TAG_SUFFIX = re.compile(r"(?:-t\d+p\d+)?-ctx\d+k(?:-[a-z]+)?$")
_CTX_TOKEN = re.compile(r"(?<![a-z0-9])ctx\d+k(?![a-z0-9])")
_DRAFT_RE = re.compile(r"dflash|draft", re.IGNORECASE)
# Quantisation phrases (q4_k_m, q8_0, UD-Q4_K_XL, oQ4e) — stripped whole, since
# their fragments (q, k, m, xl) are not otherwise meaningful.
_QUANT_PHRASE = re.compile(r"(?<![a-z0-9])o?q\d+[a-z0-9]*(?:_[a-z0-9]+)*")
# Bit-widths and precision formats, stripped before the digit/letter split turns
# "4bit" into "4"+"bit" and leaves the fragment behind.
_FORMAT_PHRASE = re.compile(
    r"(?<![a-z0-9])(?:\d+bits?|mxfp\d+|nvfp\d+|bf\d+|fp\d+|f\d+)(?![a-z0-9])"
)
# Formats, packaging and template-renderer tags: two ids differing only in these
# are the same model. abliterated / uncensored / heretic / distill / merged are
# deliberately absent — those are different models, not variants.
_FORMAT_TOKENS = frozenset(
    {
        "gguf",
        "mlx",
        "qat",
        "mtp",
        "dflash",
        "draft",
        "ud",
        "it",
        "instruct",
        "latest",
    }
)


def _model_entries(backend: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """(id, entry) pairs for a backend's models:, bare-string ids mapped to {}."""
    out: list[tuple[str, dict[str, Any]]] = []
    for m in backend.get("models") or []:
        if isinstance(m, str):
            out.append((m, {}))
        elif isinstance(m, dict) and m.get("id"):
            out.append((str(m["id"]), m))
    return out


def _weights_tag(model_id: str) -> str:
    """GGUF weights identity: one file across ctxNk, :latest and case variants."""
    return _CTX_TAG_SUFFIX.sub("", model_id).removesuffix(":latest").lower()


def _lineage_key(model_id: str) -> frozenset[str]:
    """Model-lineage tokens: namespace, quant, format and window removed.

    Ids differing only in those tokens (``gemma4:26b-a4b-it-qat``,
    ``gemma-4-26b-a4b-it-4bit``, ``...-GGUF:Q4_K_M-ctx32k``) share a key;
    abliterated/uncensored/heretic/distill builds keep their own.
    """
    text = model_id.lower().removesuffix(".gguf")
    text = text.rsplit("/", 1)[-1]  # org/namespace prefix
    text = text.rsplit("--", 1)[-1]  # flattened org--name prefix
    text = _CTX_TOKEN.sub("-", text)
    text = _QUANT_PHRASE.sub("-", text)
    text = _FORMAT_PHRASE.sub("-", text)
    tokens = (t for t in re.findall(r"[a-z]+|\d+", text) if t not in _FORMAT_TOKENS)
    return frozenset(tokens)


def _keep_reasons(backends: list[dict[str, Any]]) -> set[str]:
    """Weights-tag identities whose entry carries an explicit keep_reason:."""
    return {
        _weights_tag(mid)
        for be in backends
        for mid, entry in _model_entries(be)
        if entry.get("keep_reason")
    }


def _omlx_seats(backends: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Every oMLX-served checkpoint (deduped across groups) → its model entry."""
    seats: dict[str, dict[str, Any]] = {}
    for be in backends:
        if be.get("type") == "omlx":
            for mid, entry in _model_entries(be):
                seats.setdefault(mid, entry)
    return seats


def _families(backends: list[dict[str, Any]]) -> list[dict[str, set[str]]]:
    """Model families: oMLX checkpoints and GGUF weights sharing a lineage.

    Members are linked two ways — the `aliases:` edge (canonical GGUF hint →
    oMLX checkpoint) and the normalised lineage key of the id itself, so quant
    variants that were never aliased still land in the same family.
    """
    parent: dict[tuple[str, str], tuple[str, str]] = {}

    def find(node: tuple[str, str]) -> tuple[str, str]:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def link(a: tuple[str, str], b: tuple[str, str]) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    display: dict[str, str] = {}

    def weight_node(model_id: str) -> tuple[str, str]:
        key = _weights_tag(model_id)
        display.setdefault(key, model_id)
        return ("gguf", key)

    for be in backends:
        is_omlx = be.get("type") == "omlx"
        for mid, _entry in _model_entries(be):
            lineage = frozenset(_lineage_key(mid))
            if not lineage:
                continue
            node = ("ckpt", mid) if is_omlx else weight_node(mid)
            link(node, ("key", " ".join(sorted(lineage))))
        if is_omlx:
            for hint, target in (be.get("aliases") or {}).items():
                link(("ckpt", str(target)), weight_node(str(hint)))

    comps: dict[tuple[str, str], dict[str, set[str]]] = {}
    for node in parent:
        comp = comps.setdefault(find(node), {"checkpoints": set(), "weights": set()})
        if node[0] == "ckpt":
            comp["checkpoints"].add(node[1])
        elif node[0] == "gguf":
            comp["weights"].add(display.get(node[1], node[1]))
    return [c for c in comps.values() if c["checkpoints"] or c["weights"]]


def _fleet_findings(
    seats: dict[str, dict[str, Any]],
    aliased: set[str],
    families: list[dict[str, set[str]]],
    reasons: set[str],
) -> list[dict[str, Any]]:
    """WARN findings for the fleet fallback rule, one sub-result per finding."""
    subs: list[dict[str, Any]] = []
    for mid, entry in sorted(seats.items()):
        exempt = bool(entry.get("keep_reason")) or bool(_DRAFT_RE.search(mid))
        if mid in aliased or exempt:
            continue
        subs.append(
            {
                "name": mid,
                "status": "WARN",
                "detail": "oMLX seat has no Ollama GGUF fallback",
            }
        )
    for comp in families:
        ckpts = sorted(c for c in comp["checkpoints"] if _weights_tag(c) not in reasons)
        weights = sorted(w for w in comp["weights"] if _weights_tag(w) not in reasons)
        parts = []
        if len(ckpts) > 1:
            parts.append(f"{len(ckpts)} oMLX checkpoints: {', '.join(ckpts)}")
        if len(weights) > 1:
            parts.append(f"{len(weights)} GGUF weights tags: {', '.join(weights)}")
        if parts:
            members = comp["checkpoints"] | comp["weights"]
            subs.append(
                {
                    "name": min(members, key=lambda s: (len(s), s)),
                    "status": "WARN",
                    "detail": "; ".join(parts),
                }
            )
    return subs


def _finding_summary(subs: list[dict[str, Any]]) -> str:
    """First three finding names as one truncated line, for the check detail."""
    sample = "; ".join(s["name"] for s in subs[:3])
    if len(sample) > 180:
        sample = sample[:177] + "..."
    more = f" (+{len(subs) - 3} more)" if len(subs) > 3 else ""
    return f"{len(subs)} finding(s): {sample}{more}"


@register("fleet_fallback_rule", "HY. fleet fallback rule", order=214)
def check_fleet_fallback_rule(
    config_path: str | Path | None = None,
) -> tuple[str, str, list[dict[str, Any]]]:
    """HY. One oMLX checkpoint + one Ollama GGUF fallback per model family.

    A family joins the `aliases:` pairs to ids sharing a normalised lineage key
    (namespace/quant/format/ctx stripped; abliterated/uncensored/heretic builds
    stay distinct). WARN (never FAIL) for an oMLX seat with no GGUF fallback, or
    more than one checkpoint / GGUF weights tag in a family. keep_reason: on an
    entry exempts that entry only; DFlash/draft helpers are exempt outright.
    """
    path = Path(config_path) if config_path else REPO_ROOT / "config" / "backends.yaml"
    backends = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("backends") or []
    seats = _omlx_seats(backends)
    aliased = {
        str(target)
        for be in backends
        if be.get("type") == "omlx"
        for target in (be.get("aliases") or {}).values()
    }
    families = _families(backends)
    subs = _fleet_findings(seats, aliased, families, _keep_reasons(backends))
    if not subs:
        return (
            "PASS",
            f"{len(seats)} oMLX seats in {len(families)} families — "
            "one checkpoint + one GGUF fallback each",
            [],
        )
    return "WARN", _finding_summary(subs), subs


# ── MTP intake rule (operator, 2026-10-30) ────────────────────────────────────
# Lightning MTP twins (-oQ4e-mtp) exist for Qwen3.8-27B (dense: ~1.45x, 60-65%
# accept) and Nemotron-3.5-Lightning-30B-A3B (MoE ~3B active: ~1.33x, 76-87%
# accept), plus the deleted 2026-08-10 Qwen3.6-27B-oQ8-mtp — every proven twin
# is a 27-30B side-car over a plain oMLX build it replaces. Eligibility is that
# profile widened to the 24-32B band; the evidence floor (mtp.* tensors, >=1.3x
# A/B, >=60% accept, live tool probe) is the intake bar a new twin must clear.
_MTP_RE = re.compile(r"(?<![a-z0-9])mtp(?![a-z0-9])", re.IGNORECASE)
_TOTAL_PARAMS_RE = re.compile(r"(?<![a-z0-9])(\d+)b(?![a-z0-9])", re.IGNORECASE)
_ACTIVE_PARAMS_RE = re.compile(r"(?<![a-z0-9])a(\d+)b(?![a-z0-9])", re.IGNORECASE)
_MTP_MIN_TOTAL_B, _MTP_MAX_TOTAL_B, _MTP_MAX_ACTIVE_B = 24, 32, 4


def _mtp_declined(entry: dict[str, Any]) -> bool:
    """True when the entry explicitly declines a twin: ``mtp: none`` + reason."""
    return entry.get("mtp") == "none" and bool(str(entry.get("mtp_reason") or "").strip())


def _mtp_eligible(model_id: str) -> bool:
    """The proven twin profile: 24-32B total params, dense or <=4B-active MoE."""
    totals = [int(n) for n in _TOTAL_PARAMS_RE.findall(model_id)]
    if not totals or not _MTP_MIN_TOTAL_B <= max(totals) <= _MTP_MAX_TOTAL_B:
        return False
    active = [int(n) for n in _ACTIVE_PARAMS_RE.findall(model_id)]
    return not active or min(active) <= _MTP_MAX_ACTIVE_B


def _mtp_twins_by_family(backends: list[dict[str, Any]]) -> dict[str, set[str]]:
    """oMLX checkpoint id → the MTP-twin checkpoints sharing its family."""
    family_of: dict[str, set[str]] = {}
    for comp in _families(backends):
        twins = {c for c in comp["checkpoints"] if _MTP_RE.search(c)}
        for mid in comp["checkpoints"]:
            family_of[mid] = twins
    return family_of


def _mtp_findings(
    seats: dict[str, dict[str, Any]], family_of: dict[str, set[str]]
) -> list[dict[str, Any]]:
    """WARN findings for the MTP intake rule, one sub-result per finding."""
    subs: list[dict[str, Any]] = []
    for mid, entry in sorted(seats.items()):
        if not _mtp_eligible(mid) or _MTP_RE.search(mid) or _DRAFT_RE.search(mid):
            continue
        twins = sorted(family_of.get(mid, set()))
        if _mtp_declined(entry):
            continue
        if entry.get("mtp") == "none":
            subs.append(
                {"name": mid, "status": "WARN", "detail": "mtp: none declared without a reason"}
            )
        elif twins and entry.get("keep_reason"):
            continue
        elif twins:
            subs.append(
                {
                    "name": mid,
                    "status": "WARN",
                    "detail": f"MTP twin {', '.join(twins)} should replace this plain build "
                    "(keep_reason or mtp: none + mtp_reason keeps both)",
                }
            )
        else:
            subs.append(
                {
                    "name": mid,
                    "status": "WARN",
                    "detail": "qualifying oMLX entry without an MTP twin — evaluate an "
                    "-oQ4e-mtp side-car (accept >=60%, >=1.3x A/B) or set mtp: none + mtp_reason",
                }
            )
    return subs


@register("mtp_intake_rule", "HZ. MTP intake rule", order=215)
def check_mtp_intake_rule(
    config_path: str | Path | None = None,
) -> tuple[str, str, list[dict[str, Any]]]:
    """HZ. Qualifying dense/light-MoE oMLX seats carry an MTP twin or a decline.

    Eligibility is the proven -oQ4e-mtp profile (24-32B total params, dense or
    <=4B-active MoE). WARN (never FAIL) when such a seat has no MTP twin in its
    family (evaluate a side-car or declare ``mtp: none`` + ``mtp_reason:``), or
    coexists with one without ``keep_reason:`` — the twin replaces the plain
    build unless the plain build says why both stay. The twin itself, DFlash/
    draft helpers, and out-of-band sizes are exempt.
    """
    path = Path(config_path) if config_path else REPO_ROOT / "config" / "backends.yaml"
    backends = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("backends") or []
    seats = _omlx_seats(backends)
    subs = _mtp_findings(seats, _mtp_twins_by_family(backends))
    if not subs:
        return (
            "PASS",
            f"{len(seats)} oMLX seats scanned — qualifying entries carry an MTP twin "
            "or a documented decline",
            [],
        )
    return "WARN", _finding_summary(subs), subs
