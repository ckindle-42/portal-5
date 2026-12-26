#!/usr/bin/env python3
"""Dry-run disk-reclaim audit for the Ollama model store.

Errs heavily toward KEEP. A model is a candidate only if its base tag
(``-ctxNk`` suffix stripped, case-folded) appears nowhere in: workspace
``model_hint``/``variants[*].model_hint`` in config/portal.yaml, a broad
grep of config/portal/tests source, or a documented exclusion in either
prior config/UNUSED_MODELS_*.md audit. Candidates are further split by
whether their bench workspace (if any) has real eval evidence — checked
by BOTH the raw model tag and the workspace slug, since result files are
often keyed by workspace name, not model tag.

    python3 scripts/model_cleanup_audit.py

Never calls `ollama rm`. Report-only; a human decides what to delete.
Exits 1 when a REMOVED_CLOSED identity is still named by live seating config.
Writes two files: ${PORTAL_DATA_ROOT}/reports/model_cleanup_audit.md (full categorization,
gitignored, regenerated fresh each run) and config/PENDING_MODEL_VERDICTS.md
(the EVALUATED_PENDING backlog — models genuinely benched but never given a
promote/decline verdict; git-tracked, checklist-style, `- [x]` lines survive
a rerun so this can't silently regenerate over a recorded decision again).
"""

from __future__ import annotations

import glob
import json
import os
import plistlib
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, cast

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = Path(os.environ.get("PORTAL_DATA_ROOT", str(Path.home() / "AI_Output" / "portal-data")))
OLLAMA_URL = "http://localhost:11434"

CODE_SEARCH_GLOBS = ["config/*.yaml", "config/personas/*.yaml", "portal/**/*.py", "tests/**/*.py"]
RESULT_SEARCH_GLOBS = [
    "live/benchmarks/results/**/*",
    "results/**/*",
    "tests/results/**/*",
    "portal/modules/security/core/results/candidates/**/*",
    "portal/modules/security/core/results/checkpoints/**/*",
    "portal/modules/security/core/results/antares_probe/**/*",
    "reports/**/*",
]
PRIOR_AUDIT_DOCS = ["config/UNUSED_MODELS_20260721.md", "config/UNUSED_MODELS_20260810.md"]
# This script's own output: lists every model by name, so treating it as
# evidence would make a model's "never evaluated" finding self-poison into
# fake "evaluated" evidence on the very next run. Excluded, not just ignored.
SELF_OUTPUT_RELPATHS = {"reports/model_cleanup_audit.md", "config/PENDING_MODEL_VERDICTS.md"}


OLLAMA_PLIST = Path("/Library/LaunchDaemons/com.portal5.ollama.plist")


def ollama_store() -> Path:
    """The model store the running daemon uses, from its LaunchDaemon."""
    try:
        env = plistlib.loads(OLLAMA_PLIST.read_bytes()).get("EnvironmentVariables", {})
    except OSError:
        env = {}
    return Path(env.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")


def hidden_builds(store: Path) -> list[dict[str, Any]]:
    """Engine builds under library/llamacpp, which ``ollama list`` never shows.

    Owners are the installed tags sharing the build's weights, else the tag its manifest names.
    """
    builds: list[dict[str, Any]] = []
    owners: dict[str, set[str]] = {}
    for tree in ("manifests", "manifests-v2"):
        for path in sorted((store / tree).rglob("*")):
            if not path.is_file():
                continue
            try:
                layers = json.loads(path.read_text()).get("layers") or []
            except (OSError, ValueError, AttributeError):
                continue
            weights = {
                layer["digest"]: layer.get("size", 0)
                for layer in layers
                if layer.get("mediaType") == "application/vnd.ollama.image.model"
            }
            parts = path.relative_to(store / tree).parts
            if "llamacpp" in parts:
                named = {str(layer["from"]) for layer in layers if layer.get("from")}
                builds.append({"tree": tree, "id": parts[-1], "weights": weights, "named": named})
                continue
            tag = f"{'/'.join(parts[:-1])}:{parts[-1]}".removeprefix("registry.ollama.ai/")
            for digest in weights:
                owners.setdefault(digest, set()).add(tag.removeprefix("library/"))
    for build in builds:
        build["installed"] = sorted(set().union(*(owners.get(d, ()) for d in build["weights"])))
    return builds


def render_hidden_builds(builds: list[dict[str, Any]]) -> list[str]:
    lines = [
        "",
        f"## Hidden engine builds in the Ollama store ({len(builds)})",
        "",
        "Not shown by `ollama list`. Listed for information; an unknown owner is not proof of disuse.",
        "",
    ]
    for build in builds:
        owner = ", ".join(build["installed"])
        if not owner and build["named"]:
            owner = f"unknown (manifest names {', '.join(sorted(build['named']))})"
        lines.append(
            f"- {gb(sum(build['weights'].values())):.1f} GB  `{build['tree']}/{build['id'][:12]}`"
            f" — {owner or 'unknown'}"
        )
    return lines if builds else [*lines, "(none)"]


def base(tag: str) -> str:
    return re.sub(r"-ctx\d+k$", "", tag, flags=re.I).lower()


def fetch_on_disk() -> list[dict[str, Any]]:
    with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=10) as r:
        return cast(list[dict[str, Any]], json.load(r).get("models", []))


def read_globs(patterns: list[str]) -> str:
    return "\n".join(text for _, text, _ in read_globs_indexed(patterns))


_MATCHABLE_ROW_KEYS = ("model", "workspace", "routed_model", "persona_slug", "workspace_model")


def _row_match_values(text: str) -> frozenset[str] | None:
    """For a bench-results JSON with a top-level 'results' list, return the
    lowered set of {model, workspace, routed_model, persona_slug,
    workspace_model} field values across all rows. None if the file doesn't
    parse as that shape — caller falls back to whole-text substring matching.

    Whole-file substring matching (the prior behaviour) false-positives on
    any tag/workspace name that happens to appear in the file's OWN
    metadata — every bench_tps run embeds the full prompt library and
    backend/group config at the top level, so a workspace slug like
    'bench-aquila-mini-35b-a3b' matches every bench_tps file ever written,
    not just ones that actually tested that tag. Row-scoped matching is
    what pending_verdicts_evidence.py's mine_tps_json already does — this
    brings evidence_files() in line with it."""
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None
    rows = data.get("results") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return None
    values: set[str] = set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        for key in _MATCHABLE_ROW_KEYS:
            v = r.get(key)
            if isinstance(v, str) and v:
                values.add(v.lower())
    return frozenset(values)


def read_globs_indexed(patterns: list[str]) -> list[tuple[str, str, frozenset[str] | None]]:
    """Like read_globs but keeps (relpath, lowered_content, row_match_values)
    triples so evidence is citable. Content is lowered once here, not per-
    lookup — with ~2500 result files and dozens of candidate models,
    re-lowering per lookup is the difference between seconds and minutes."""
    out = []
    for pattern in patterns:
        base = Path(pattern) if os.path.isabs(pattern) else REPO_ROOT / pattern
        for path in glob.glob(str(base), recursive=True):
            p = Path(path)
            if not p.is_file():
                continue
            if p.is_relative_to(REPO_ROOT):
                relpath = str(p.relative_to(REPO_ROOT))
            elif p.is_relative_to(DATA_ROOT):
                relpath = str(p.relative_to(DATA_ROOT))
            else:
                relpath = str(p)
            if relpath in SELF_OUTPUT_RELPATHS:
                continue
            # Part B2's model-card fetch cache mentions every pending tag by
            # construction (it's keyed by tag) but never contains TPS/quality
            # evidence — citing it just crowds out real evidence files,
            # especially now that _evidence_sort_key prefers recency and the
            # cache is refreshed alongside every fleet run.
            if relpath.startswith("reports/model_cards/"):
                continue
            # pending_verdicts_evidence.py / _report.py's own timestamped
            # output (reports/PENDING_VERDICTS_EVIDENCE_<UTC>.md,
            # PENDING_VERDICTS_ANALYSIS_<UTC>.md) mentions every pending
            # tag by construction and can contain closeout-verdict-shaped
            # words ("decline", "pass", etc.) in its own suggested-verdict
            # prose. SELF_OUTPUT_RELPATHS can't list these — the filename
            # changes every run — so they need a prefix match instead.
            # Without this, mine_closeout_verdict() in
            # pending_verdicts_evidence.py can pick up its own PRIOR run's
            # suggestion as if it were an independent closeout signal: a
            # self-referential feedback loop, not new evidence.
            _report_prefixes = (
                "reports/PENDING_VERDICTS_EVIDENCE_",
                "reports/PENDING_VERDICTS_ANALYSIS_",
                "reports/RECLAIM_PLAN_",
            )
            if relpath.startswith(_report_prefixes):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            lowered = text.lower()
            out.append((relpath, lowered, _row_match_values(lowered)))
    return out


def production_bases() -> set[str]:
    """Every model a live production workspace can route to: top-level model_hint
    plus every variant's model_hint. The Layer-1 router model is production infra
    too but isn't a workspace, so it's added explicitly."""
    from portal.platform.inference.config import load_bench_workspaces_raw

    d = yaml.safe_load((REPO_ROOT / "config" / "portal.yaml").read_text())
    d.setdefault("workspaces", {}).update(load_bench_workspaces_raw(REPO_ROOT))
    bases = set()
    for k, v in d.get("workspaces", {}).items():
        if k.startswith("bench-"):
            continue
        if v.get("model_hint"):
            bases.add(base(v["model_hint"]))
        for variant in (v.get("variants") or {}).values():
            if isinstance(variant, dict) and variant.get("model_hint"):
                bases.add(base(variant["model_hint"]))
    bases.add(base("hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M"))
    return bases


def bench_workspaces_by_base() -> dict[str, list[str]]:
    from portal.platform.inference.config import load_bench_workspaces_raw

    d = yaml.safe_load((REPO_ROOT / "config" / "portal.yaml").read_text())
    d.setdefault("workspaces", {}).update(load_bench_workspaces_raw(REPO_ROOT))
    out: dict[str, list[str]] = {}
    for k, v in d.get("workspaces", {}).items():
        if k.startswith("bench-") and v.get("model_hint"):
            out.setdefault(base(v["model_hint"]), []).append(k)
    return out


def documented_keep_tags() -> set[str]:
    """Tags mentioned anywhere in either prior UNUSED_MODELS audit doc — a tag that
    appears there has already been individually adjudicated, one way or another."""
    tags = set()
    for doc in PRIOR_AUDIT_DOCS:
        p = REPO_ROOT / doc
        if p.exists():
            tags.add(p.read_text(encoding="utf-8", errors="ignore").lower())
    return tags


def catalog_verdict(tag: str) -> str | None:
    """DROPPED or PROMOTED if the model's OWN catalog unit title says so (matching
    by title, not body, avoids false hits from another unit's cross-reference)."""
    for path in glob.glob(str(REPO_ROOT / "portal_wiki/canonical/unit-model-catalog-*.md")):
        text = Path(path).read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'title: "(.*?)"', text, re.S)
        title = (m.group(1) if m else "").replace("\\u2014", "—").replace("\\", "")
        if tag not in title:
            continue
        if re.search(r"dropped|not.?adopted", title, re.I):
            return "DROPPED"
        if re.search(r"promoted", title, re.I):
            return "PROMOTED"
    return None


# Full YYYYMMDDTHHMMSS when present (sub-day precision — required for
# same-day recency ordering, see _evidence_sort_key), else date-only.
_EVIDENCE_TS_FULL_RE = re.compile(r"(20\d{6}T\d{6})Z?")
_EVIDENCE_TS_DATE_RE = re.compile(r"(20\d{6})")


def _evidence_sort_key(relpath: str) -> float:
    """Most-recent-first key for evidence files. Filename timestamp wins when
    present; falls back to mtime.

    Without this, render_ledger's evidence[:3] truncation picks up whatever
    3 files glob.glob happens to return first — arbitrary filesystem order,
    not recency — which can silently hide fresh post-boundary evidence
    behind old citations for any tag that already had 3+ evidence files.
    That would defeat the whole stack-boundary freshness mechanism.

    Sub-day precision matters: a date-only key ties every same-day file
    together, and Python's stable sort then falls back to glob's arbitrary
    filesystem order — a fresh 23:09 re-run can rank BEHIND a stale 01:47
    run from the same calendar day purely by chance. pending_verdicts_
    evidence.py/_report.py's own TS_RE stays date-only deliberately (they
    only need day-granularity for the stack-boundary freshness check, not
    a same-day total order), so this is intentionally not shared with them."""
    import datetime as _dt

    m = _EVIDENCE_TS_FULL_RE.search(relpath)
    if m:
        try:
            return _dt.datetime.strptime(m.group(1), "%Y%m%dT%H%M%S").timestamp()
        except ValueError:
            pass
    m = _EVIDENCE_TS_DATE_RE.search(relpath)
    if m:
        try:
            return _dt.datetime.strptime(m.group(1), "%Y%m%d").timestamp()
        except ValueError:
            pass
    try:
        return (REPO_ROOT / relpath).stat().st_mtime
    except OSError:
        return 0.0


def _evidence_harness(relpath: str) -> str:
    """Harness prefix from a results filename (e.g. 'vision_probe' from
    'vision_probe_20260811T200619Z.json'). Everything before the first
    run of the YYYYMMDDT timestamp; falls back to the bare filename stem
    for anything that doesn't follow the convention."""
    base = Path(relpath).stem
    m = re.match(r"(.+?)_20\d{6}T", base)
    return m.group(1) if m else base


def evidence_files(
    tag: str, bench_ws: list[str], result_files: list[tuple[str, str, frozenset[str] | None]]
) -> list[str]:
    tag_l = tag.lower()
    ws_l = [w.lower() for w in bench_ws]
    needles = {tag_l, *ws_l}
    matches = []
    for relpath, text_l, row_values in result_files:
        if row_values is not None:
            # Structured results JSON: match only against actual per-row
            # model/workspace fields, not the file's own metadata (which
            # embeds the full fleet config and would substring-match almost
            # any tag/workspace name regardless of what that run tested).
            if needles & row_values:
                matches.append(relpath)
        elif tag_l in text_l or any(w in text_l for w in ws_l):
            # Unstructured evidence (.txt probes, sec_bench logs, etc.) has
            # no row shape to scope matching to — whole-text substring is
            # the best available signal.
            matches.append(relpath)
    by_recency = sorted(matches, key=_evidence_sort_key, reverse=True)

    # Guarantee harness diversity survives the downstream evidence[:6]
    # truncation. Pure-recency sort lets a widely-referenced tag's many
    # generic bench_tps runs crowd out its one capability-specific probe
    # result (vision_probe, security_exec_probe, ...) — the render cap never
    # even sees it, so the coherence gate (which reads only cited evidence)
    # wrongly flags a model as needing re-bench when valid evidence already
    # exists on disk. Front-load the newest file per distinct harness, then
    # fill the rest in recency order.
    seen_harness: set[str] = set()
    diverse: list[str] = []
    rest: list[str] = []
    for f in by_recency:
        h = _evidence_harness(f)
        if h not in seen_harness:
            seen_harness.add(h)
            diverse.append(f)
        else:
            rest.append(f)
    return diverse + rest


def classify(
    m: dict[str, Any],
    *,
    prod_bases: set[str],
    bench_by_base: dict[str, Any],
    code_corpus: str,
    result_files: list[tuple[str, str, frozenset[str] | None]],
    prior_docs: set[str],
) -> tuple[str, list[str]]:
    """Returns (category, evidence_files) — evidence_files only populated for
    EVALUATED_PENDING, since that's the category a human needs to act on."""
    tag = m["name"]
    b = base(tag)

    if b in prod_bases:
        return "PRODUCTION", []
    if any(tag.lower() in doc for doc in prior_docs):
        return "DOCUMENTED_KEEP", []

    tag_l = tag.lower()
    code_referenced = tag_l in code_corpus or (
        tag_l.endswith(":latest") and tag_l.rsplit(":", 1)[0] in code_corpus
    )

    verdict = catalog_verdict(tag)
    if verdict == "DROPPED":
        return "DROPPED_VERDICT", []
    if verdict == "PROMOTED":
        return "PROMOTED_NOT_WIRED", []

    bench_ws = bench_by_base.get(b, [])
    evidence = evidence_files(tag, bench_ws, result_files)

    if not bench_ws and not code_referenced:
        return "NO_WORKSPACE_ORPHAN", []
    if evidence:
        return "EVALUATED_PENDING", evidence
    return "NEVER_EVALUATED", []


def gb(nbytes: int) -> float:
    return nbytes / (1024**3)


LEDGER_PATH = REPO_ROOT / "config" / "PENDING_MODEL_VERDICTS.md"
CHECKED_RE = re.compile(r"^- \[(x| )\] `([^`]+)`")


def _existing_state() -> dict[str, dict[str, Any]]:
    """Return {tag: {"checked": bool, "extras": [str]}} for entries in the
    tracked ledger, preserving *any* operator-added bullet lines beneath an
    entry (verdict:, reason:, notes:, etc.) across reruns. The audit script
    regenerates the file every run; without this, the operator's recorded
    decisions would be silently erased on the next run.

    An 'extra' is any indented bullet under an entry that is not a
    regenerated `- evidence:` line — those are re-derived fresh from the
    live evidence corpus each run and never preserved."""
    if not LEDGER_PATH.exists():
        return {}
    state: dict[str, dict[str, Any]] = {}
    current = None
    for line in LEDGER_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = CHECKED_RE.match(line)
        if m:
            current = m.group(2)
            state[current] = {"checked": m.group(1) == "x", "extras": []}
            continue
        if current is None:
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if not line.startswith("  -"):
            continue
        if stripped.startswith("- evidence:"):
            continue
        state[current]["extras"].append(line)
    return state


def render_ledger(pending: list[tuple[dict[str, Any], list[str]]]) -> str:
    """A git-tracked, human-editable checklist for the EVALUATED_PENDING backlog:
    models that were actually benched but never got a promote/decline verdict.
    Regenerating this file (re-running the audit) preserves any `- [x]` already
    checked off, so operator progress survives a rerun instead of vanishing."""
    state = _existing_state()
    lines = [
        "# Pending model verdicts",
        "",
        "Models benched with real evaluation evidence on file, but never given a",
        "final promote-or-decline decision. Generated by",
        "`scripts/model_cleanup_audit.py` — rerun it to refresh; `- [x]` lines are",
        "preserved across reruns so checking one off here doesn't get lost.",
        "",
        f"**{len(pending)} models pending, {sum(gb(m['size']) for m, _ in pending):.1f} GB.**",
        "",
        "Check the box once a decision is made and recorded (promote → wire the",
        "`model_hint`/config change; decline → add a DROPPED verdict to its",
        "`unit-model-catalog-*.md`, or straight to `ollama rm` if no catalog unit",
        "exists yet).",
        "",
    ]
    for m, evidence in sorted(pending, key=lambda x: -x[0]["size"]):
        prior = state.get(m["name"], {"checked": False, "extras": []})
        box = "x" if prior["checked"] else " "
        lines.append(f"- [{box}] `{m['name']}` — {gb(m['size']):.1f} GB")
        # 6, not 3: with several capability-specific probe scripts now
        # landing fresh evidence for the same tag on the same day (TPS
        # sweep + vision/long-context/refusal/MTP probes), 3 slots crowd
        # out real matches with incidental substring citations (e.g. an
        # MTP probe's "base_tag" field mentioning a dense model that has
        # no actual matching row in that file). More headroom reduces
        # that risk without meaningfully bloating the ledger.
        for f in evidence[:6]:
            lines.append(f"  - evidence: `{f}`")
        for extra in prior["extras"]:
            lines.append(extra)
    lines.append("")
    return "\n".join(lines)


def render_report(categorized: dict[str, list[dict[str, Any]]]) -> str:
    lines = ["# Model cleanup audit (dry-run — nothing deleted)", ""]
    order = [
        "PRODUCTION",
        "DOCUMENTED_KEEP",
        "PROMOTED_NOT_WIRED",
        "DROPPED_VERDICT",
        "NO_WORKSPACE_ORPHAN",
        "NEVER_EVALUATED",
        "EVALUATED_PENDING",
    ]
    for cat in order:
        items = categorized.get(cat, [])
        total = sum(gb(m["size"]) for m in items)
        lines.append(f"## {cat}: {len(items)} models, {total:.1f} GB")
        lines.append("")
        for m in sorted(items, key=lambda x: -x["size"]):
            lines.append(f"- {gb(m['size']):.1f} GB  `{m['name']}`")
        lines.append("")
    return "\n".join(lines)


REGISTER_TASKS = REPO_ROOT / "docs" / "MODEL_FLEET_CLOSEOUT_20260906.tasks.json"
POINTER_PATH = REPO_ROOT / "config" / "PENDING_MODEL_VERDICTS.md"


def _load_register() -> dict[str, str] | None:
    """Final dispositions from the fleet closeout register (authoritative).

    When present, the audit reports explicit final dispositions and true
    unresolved task exceptions — it never regenerates a "pending" category
    (the pre-closeout behavior), because an open-ended pending ledger is
    exactly what the closeout retired. Returns None when the register is
    absent so the legacy path still works on historical checkouts."""
    if not REGISTER_TASKS.exists():
        return None
    data = json.loads(REGISTER_TASKS.read_text(encoding="utf-8"))
    disp: dict[str, str] = {}
    for item in data.get("items", []):
        ident = item.get("exact_identity")
        state = item.get("final_disposition")
        if ident and state:
            disp[ident] = state
    for extra in data.get("extra_identities", []):
        ident = extra.get("identity")
        state = extra.get("final_disposition")
        if ident and state:
            disp[ident] = state
    # oMLX-tree entries never appear in /api/tags; exclude from drift checks
    for item in data.get("items", []):
        if item.get("kind") == "omlx_entry":
            disp.pop(item.get("exact_identity"), None)
    return disp


def _canon(tag: str) -> str:
    t = tag[len("registry.ollama.ai/") :] if tag.startswith("registry.ollama.ai/") else tag
    return t[len("library/") :] if t.startswith("library/") else t


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}
    return cast(dict[str, Any], data)


def _record(refs: dict[str, list[str]], ident: object, source: str) -> None:
    if not isinstance(ident, str) or not ident:
        return
    bucket = refs.setdefault(ident, [])
    if source not in bucket:
        bucket.append(source)


def _backend_model_ids(repo_root: Path, refs: dict[str, list[str]]) -> None:
    cfg = _load_yaml(repo_root / "config" / "backends.yaml")
    for backend in cfg.get("backends") or []:
        if not isinstance(backend, dict):
            continue
        bid = backend.get("id", "?")
        for model in backend.get("models") or []:
            if isinstance(model, dict):
                _record(refs, model.get("id"), f"config/backends.yaml [{bid}].models.id")


def _workspace_hints(cfg: dict[str, Any], source_file: str, refs: dict[str, list[str]]) -> None:
    for ws_id, ws in (cfg.get("workspaces") or {}).items():
        if not isinstance(ws, dict):
            continue
        _record(refs, ws.get("model_hint"), f"{source_file} [{ws_id}].model_hint")
        for variant_id, variant in (ws.get("variants") or {}).items():
            if isinstance(variant, dict):
                _record(
                    refs,
                    variant.get("model_hint"),
                    f"{source_file} [{ws_id}::{variant_id}].model_hint",
                )


def _persona_pins(repo_root: Path, refs: dict[str, list[str]]) -> None:
    persona_dir = repo_root / "config" / "personas"
    if not persona_dir.is_dir():
        return
    for path in sorted(persona_dir.rglob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            _record(refs, data.get("model_pin"), f"{path.relative_to(repo_root)} model_pin")


def _council_models(repo_root: Path, refs: dict[str, list[str]]) -> None:
    path = repo_root / "config" / "compliance" / "council.yaml"
    for seat in _load_yaml(path).get("seats") or []:
        if isinstance(seat, dict):
            _record(
                refs,
                seat.get("model"),
                f"config/compliance/council.yaml [{seat.get('id', '?')}].model",
            )


def live_config_model_ids(repo_root: Path) -> dict[str, list[str]]:
    """Exact model ids from seating config, ignoring comments and prose."""
    refs: dict[str, list[str]] = {}
    _backend_model_ids(repo_root, refs)
    _workspace_hints(_load_yaml(repo_root / "config" / "portal.yaml"), "config/portal.yaml", refs)
    _workspace_hints(
        _load_yaml(repo_root / "config" / "bench_workspaces.yaml"),
        "config/bench_workspaces.yaml",
        refs,
    )
    _persona_pins(repo_root, refs)
    _council_models(repo_root, refs)
    return refs


def removed_closed_live_refs(
    disp: dict[str, str], live_ids: dict[str, list[str]]
) -> list[tuple[str, list[str]]]:
    """REMOVED_CLOSED identities that live seating config still names."""
    return [
        (ident, live_ids[ident])
        for ident in sorted(live_ids)
        if disp.get(ident) == "REMOVED_CLOSED"
    ]


def render_disposition_report(
    disp: dict[str, str],
    on_disk: list[dict[str, Any]],
    live_refs: list[tuple[str, list[str]]] | None = None,
) -> str:
    disk_tags = {_canon(m.get("name", "")) for m in on_disk}
    counts: dict[str, int] = {}
    for state in disp.values():
        counts[state] = counts.get(state, 0) + 1
    removed_on_disk = sorted(t for t in disk_tags if disp.get(t) == "REMOVED_CLOSED")
    integrated_absent = sorted(
        t for t, s in disp.items() if s == "INTEGRATED" and t not in disk_tags
    )
    lines = [
        "# Model disposition report (fleet closeout register)",
        "",
        f"Source: `{REGISTER_TASKS.relative_to(REPO_ROOT)}` — terminal dispositions only.",
        "This audit does NOT regenerate a pending ledger.",
        "",
        "| Disposition | Count |",
        "|---|---:|",
    ]
    for state in ("INTEGRATED", "RETAINED_FOR_PURPOSE", "REMOVED_CLOSED"):
        lines.append(f"| {state} | {counts.get(state, 0)} |")
    lines += [
        "",
        f"## True cleanup exceptions — REMOVED_CLOSED still on disk ({len(removed_on_disk)})",
        "",
    ]
    lines += [f"- `{t}`" for t in removed_on_disk] or ["(none — removals verified absent)"]
    lines += [
        "",
        f"## Config drift — INTEGRATED but absent from store ({len(integrated_absent)})",
        "",
    ]
    lines += [f"- `{t}`" for t in integrated_absent] or ["(none)"]
    refs = live_refs or []
    lines += [
        "",
        f"## Config drift — REMOVED_CLOSED referenced by live config ({len(refs)})",
        "",
    ]
    if refs:
        for ident, sources in refs:
            lines.append(f"- `{ident}` — {', '.join(sources)}")
    else:
        lines.append("(none)")
    return "\n".join(lines) + "\n"


def main() -> int:
    print("Fetching on-disk Ollama models...")
    on_disk = fetch_on_disk()
    print(f"  {len(on_disk)} models on disk")

    disp = _load_register()
    if disp is not None:
        live_refs = removed_closed_live_refs(disp, live_config_model_ids(REPO_ROOT))
        report = render_disposition_report(disp, on_disk, live_refs)
        report += "\n".join(render_hidden_builds(hidden_builds(ollama_store()))) + "\n"
        out_path = DATA_ROOT / "reports" / "model_cleanup_audit.md"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report)
        print(report)
        print(f"Wrote {out_path}")
        print(
            "Ledger retired: config/PENDING_MODEL_VERDICTS.md is a historical pointer; "
            "dispositions come from the fleet closeout register."
        )
        if live_refs:
            print(
                f"FAIL — {len(live_refs)} REMOVED_CLOSED identity(s) still named by live config.",
                file=sys.stderr,
            )
            return 1
        return 0

    prod_bases = production_bases()
    bench_by_base = bench_workspaces_by_base()
    code_corpus = read_globs(CODE_SEARCH_GLOBS)
    result_files = read_globs_indexed(
        RESULT_SEARCH_GLOBS
        + [
            str(DATA_ROOT / "live/benchmarks/results/**/*"),
            str(DATA_ROOT / "reports/**/*"),
            str(DATA_ROOT / "docs/*RUN*.json"),
        ]
    )
    prior_docs = documented_keep_tags()

    categorized: dict[str, list[dict[str, Any]]] = {}
    pending: list[tuple[dict[str, Any], list[str]]] = []
    for m in on_disk:
        cat, evidence = classify(
            m,
            prod_bases=prod_bases,
            bench_by_base=bench_by_base,
            code_corpus=code_corpus,
            result_files=result_files,
            prior_docs=prior_docs,
        )
        categorized.setdefault(cat, []).append(m)
        if cat == "EVALUATED_PENDING":
            pending.append((m, evidence))

    for cat, items in categorized.items():
        print(f"  {cat}: {len(items)} models, {sum(gb(m['size']) for m in items):.1f} GB")

    out_path = DATA_ROOT / "reports" / "model_cleanup_audit.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_report(categorized))
    print(f"\nWrote {out_path}")

    LEDGER_PATH.write_text(render_ledger(pending))
    print(f"Wrote {LEDGER_PATH} ({len(pending)} pending verdicts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
