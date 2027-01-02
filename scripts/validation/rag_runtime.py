"""RAG/VL runtime gates (TASK_VL_RETRIEVAL_HARDENING_AND_CLOSEOUT_V2 D3).

`validate_system.py` is the pre-bench gate and the v9 acceptance path. Before
this it had no VL-server check, no LanceDB mount check, and no venv/lock drift
check — so a bench run or acceptance sweep passed green with retrieval down, the
same blind spot that let T9 ship a non-loading model. These three checks shell
out to the same primitives the runtime and the pytest gates use, so there is one
implementation with two entry points.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from typing import Any

from portal.platform.uv_tool import uv_argv

from ._shared import REPO_ROOT
from .registry import register


@register("vl_retrieval_ready", "GY. VL retrieval server", order=47)
def check_vl_retrieval_ready() -> tuple[str, str, list[dict[str, Any]]]:
    """GY — the retrieval surface RAG and compliance embed through
    (``VL_RETRIEVAL_URL``, default EG2's ``:8946/vl``) answers /ready with the
    expected embedding dim. WARN (not FAIL) when nothing is listening at all —
    that is "stack down", the convention used by the fleet-health check — but
    FAIL when it answers wrongly (wrong dim, ready:false), which is the T9-shape
    failure this gate exists to catch.
    """
    base = os.environ.get("VL_RETRIEVAL_URL", "http://localhost:8946/vl")
    base = base.replace("host.docker.internal", "localhost").rstrip("/")
    want_dim = int(os.environ.get("VL_EMBEDDING_DIM", "768"))
    url = f"{base}/ready"
    try:
        with urllib.request.urlopen(url, timeout=5) as r:  # noqa: S310 - fixed localhost
            body = json.loads(r.read().decode())
            code = r.getcode()
    except urllib.error.HTTPError as e:  # 503 => ready:false, still a real answer
        try:
            body = json.loads(e.read().decode())
            code = e.code
        except Exception:  # noqa: BLE001
            return "FAIL", f"{url} returned HTTP {e.code} with no JSON body", []
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return "WARN", f"nothing listening at {base} (stack down — not a failure)", []

    subs = [
        {
            "name": "ready",
            "status": "PASS" if body.get("ready") else "FAIL",
            "detail": str(body.get("ready")),
        },
        {
            "name": f"dim == {want_dim}",
            "status": "PASS" if body.get("dim") == want_dim else "FAIL",
            "detail": str(body.get("dim")),
        },
    ]
    ok = body.get("ready") and body.get("dim") == want_dim and code == 200
    return (
        "PASS" if ok else "FAIL",
        f"{url}: ready={body.get('ready')} dim={body.get('dim')}",
        subs,
    )


@register("memory_graph_intact", "HB. memory graph intact", order=50)
def check_memory_graph_intact() -> tuple[str, str, list[dict[str, Any]]]:
    """HB — the memory MCP's store has its graph tables, not just `memory`
    (C2). A restore that brings back the memory table but not
    memory_entities/relations shows as stored>0 with entities==0 — the exact
    shape that made T8's 73/216/193 hard to reconcile. WARN when :8920 is down.
    """
    try:
        with urllib.request.urlopen("http://localhost:8920/health", timeout=5) as r:  # noqa: S310
            body = json.loads(r.read().decode())
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return "WARN", "memory MCP :8920 not answering (stack down — not a failure)", []
    g = body.get("graph") or {}
    stored = body.get("stored", 0)
    intact = g.get("intact", stored == 0)
    return (
        "PASS" if intact else "FAIL",
        f"stored={stored} entities={g.get('entities')} relations={g.get('relations')} intact={intact}",
        [],
    )


@register("lance_volume_mounted", "GZ. LanceDB volume mounted", order=48)
def check_lance_volume_mounted() -> tuple[str, str, list[dict[str, Any]]]:
    """GZ — the configured PORTAL5_LANCE_DIR passes require_lance_dir: if it is
    under /Volumes/<vol>, <vol> is a real mount, not a stray boot-disk tree."""
    from portal.platform.lance_guard import LanceStoreUnavailableError, require_lance_dir

    lance_dir = os.environ.get("PORTAL5_LANCE_DIR", "/Volumes/data01/portal5_lance")
    try:
        require_lance_dir(lance_dir)
    except LanceStoreUnavailableError as e:
        return "FAIL", str(e), []
    return "PASS", f"{lance_dir} — volume ok", []


@register("venv_lock_no_drift", "HA. venv/lock drift", order=49)
def check_venv_lock_no_drift() -> tuple[str, str, list[dict[str, Any]]]:
    """HA — the project venv matches uv.lock. A bench/acceptance run against a
    silently-diverged runtime is how the VL runtime was lost. Same probe as
    scripts/lib/venv_preflight.sh and check_updates.check_python_deps."""
    try:
        r = subprocess.run(
            uv_argv("sync", "--all-extras", "--frozen", "--check"),
            capture_output=True,
            text=True,
            timeout=120,
            cwd=REPO_ROOT,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return "WARN", f"could not run uv sync --check: {e}", []
    if r.returncode == 0:
        return "PASS", "venv matches uv.lock", []
    diff = [
        ln.strip()
        for ln in (r.stdout + r.stderr).splitlines()
        if ln.strip().startswith(("+", "-", "~"))
    ]
    ahead = any(ln.startswith(("-", "~")) for ln in diff)
    where = "venv AHEAD of lock (do NOT `uv sync`)" if ahead else "venv behind lock"
    return (
        "FAIL",
        f"drift: {where}; {len(diff)} package(s)",
        [{"name": ln, "status": "FAIL", "detail": ""} for ln in diff[:20]],
    )


@register("evidence_headers", "HC. reports/runtime evidence headers", order=51)
def check_evidence_headers() -> tuple[str, str, list[dict[str, Any]]]:
    """HC — every evidence file under reports/runtime/ carries the C3 header
    (command / inputs / resolved-versions / timestamp) and is non-empty. A
    fingerprint without versions cannot say what it fingerprinted; an empty
    file proves nothing."""
    from scripts.lib.evidence_header import check_reports_headers

    bad = check_reports_headers(REPO_ROOT)
    if not bad:
        return "PASS", "all reports/runtime evidence files carry a C3 header", []
    return (
        "FAIL",
        f"{len(bad)} evidence file(s) missing a header / zero-byte",
        [{"name": f, "status": "FAIL", "detail": r} for f, r in bad],
    )


@register("kb_stage_set_stamp", "HD. KB stage-set stamps current", order=52)
def check_kb_stage_set_stamp() -> tuple[str, str, list[dict[str, Any]]]:
    """HD — every KB's meta stamp carries a ``stage_set`` matching the running
    rag_multimodal composition (SEAM V1 P6). A KB indexed under a different
    chunker / figure policy / fusion mode is a stale index against the shipped
    substrate — TASK_RAG_SUBSTRATE_MIGRATION migrates them one at a time, and a
    half-migrated fleet must be visible, not silent. WARN when the LanceDB
    volume is not mounted (that is "stack down"); a KB with no ``stage_set`` key
    predates the stamp and is reported as WARN, not FAIL.
    """
    from portal.platform.lance_guard import LanceStoreUnavailableError, require_lance_dir

    lance_dir = os.environ.get("PORTAL5_LANCE_DIR", "/Volumes/data01/portal5_lance")
    try:
        require_lance_dir(lance_dir)
    except LanceStoreUnavailableError:
        return "WARN", "LanceDB volume not mounted — stage-set stamps not checked", []

    try:
        from portal.modules.research.tools import rag_multimodal as rm
        from portal.platform.retrieval import store
    except ImportError as e:
        return "WARN", f"retrieval stack not importable: {e}", []

    running = rm._stage_set()
    try:
        kbs = store.list_kbs()
    except Exception as e:  # noqa: BLE001
        return "WARN", f"could not enumerate KBs: {e}", []
    if not kbs:
        return "PASS", "no KBs ingested", []

    stale, unstamped = [], []
    for kb_id in kbs:
        stamp = store.read_stamp(kb_id) or {}
        ss = stamp.get("stage_set")
        if ss is None:
            unstamped.append(kb_id)
        elif ss != running:
            changed = sorted(k for k in set(ss) | set(running) if ss.get(k) != running.get(k))
            stale.append((kb_id, ",".join(changed)))

    subs = [{"name": kb, "status": "FAIL", "detail": f"stage_set differs: {c}"} for kb, c in stale]
    subs += [
        {"name": kb, "status": "WARN", "detail": "no stage_set — predates P6"} for kb in unstamped
    ]
    if stale:
        return "FAIL", f"{len(stale)} KB(s) indexed under a stale stage set", subs
    if unstamped:
        return (
            "WARN",
            f"{len(unstamped)} KB(s) predate the stage-set stamp — re-ingest to stamp",
            subs,
        )
    return "PASS", f"all {len(kbs)} KB stamp(s) match the running stage set", []


# SUBSTRATE_MIGRATION_V1 P3.4 (O6). A KB reachable from a discovery or
# corroboration path must never have `contextualize` enabled: the heading path
# it prepends to the embedded text carries technique names and scenario family,
# and the Bully's grading wall requires that lineage never reach the cousin
# engine (discovery_bench.py:120, measurement.py:200). Enabling it there would
# inject lineage into the retrieval surface, quietly, and look like a win.
_SECURITY_KB_RE = re.compile(
    r"(?:^|[_-])(?:sec|security|bully|attack|detect|detection|mitre|"
    r"purple|purpleteam|redteam|pentest|htb|corpus|hunt|scenario)(?:$|[_-])",
    re.I,
)


@register("contextualize_security_gate", "HE. contextualize off on security KBs", order=53)
def check_contextualize_not_on_security_kb() -> tuple[str, str, list[dict[str, Any]]]:
    """HE — no KB whose id names a security / discovery / corroboration path has
    ``contextualize: true`` in its stamped stage set. Seeded-violation covered by
    ``tests/unit/test_retrieval_contextualize_gate.py`` in the style of the
    Bully's gate GP."""
    from portal.platform.lance_guard import LanceStoreUnavailableError, require_lance_dir

    lance_dir = os.environ.get("PORTAL5_LANCE_DIR", "/Volumes/data01/portal5_lance")
    try:
        require_lance_dir(lance_dir)
    except LanceStoreUnavailableError:
        return "WARN", "LanceDB volume not mounted — contextualize gate not checked", []
    try:
        from portal.platform.retrieval import store
    except ImportError as e:
        return "WARN", f"retrieval stack not importable: {e}", []
    try:
        kbs = store.list_kbs()
    except Exception as e:  # noqa: BLE001
        return "WARN", f"could not enumerate KBs: {e}", []

    violations = [
        {"name": kb, "status": "FAIL", "detail": "security-readable KB has contextualize:true"}
        for kb in kbs
        if _SECURITY_KB_RE.search(kb)
        and (store.read_stamp(kb) or {}).get("stage_set", {}).get("contextualize") is True
    ]
    if violations:
        return (
            "FAIL",
            f"{len(violations)} security-readable KB(s) with contextualize enabled",
            violations,
        )
    return "PASS", "no security-readable KB has contextualize enabled", []


@register("eg2_embedding_ready", "HN. EG2 platform embedder", order=48)
def check_eg2_embedding_ready() -> tuple[str, str, list[dict[str, Any]]]:
    """HN — the EmbeddingGemma 2 platform embedder (:8946) answers /ready
    with the expected model and native dim and all readiness probes passing
    (NaN-free, prefix asymmetry, Matryoshka renormalization). WARN when nothing
    is listening (stack down); FAIL when it answers wrongly — a wrong model or
    dim is the silent-space-swap class TASK_EMBEDDINGGEMMA2_PLATFORM_V1 retires.
    """
    port = os.environ.get("EG2_PORT", "8946")
    want_model = os.environ.get("EG2_MODEL", "google/embeddinggemma-2")
    url = f"http://localhost:{port}/ready"
    try:
        with urllib.request.urlopen(url, timeout=120) as r:  # noqa: S310 - fixed localhost
            body = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode())
        except Exception:  # noqa: BLE001
            return "FAIL", f"{url} returned HTTP {e.code} with no JSON body", []
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return "WARN", f"nothing listening on :{port} (stack down — not a failure)", []
    ident = body.get("identity") or {}
    checks = body.get("checks") or {}
    subs = [
        {
            "name": "ready",
            "status": "PASS" if body.get("ready") else "FAIL",
            "detail": str(body.get("ready")),
        },
        {
            "name": f"model == {want_model}",
            "status": "PASS" if ident.get("model") == want_model else "FAIL",
            "detail": str(ident.get("model")),
        },
        {
            "name": "native_dim == 768",
            "status": "PASS" if ident.get("native_dim") == 768 else "FAIL",
            "detail": str(ident.get("native_dim")),
        },
        *(
            {"name": k, "status": "PASS" if v else "FAIL", "detail": str(v)}
            for k, v in checks.items()
        ),
    ]
    ok = all(s["status"] == "PASS" for s in subs)
    return ("PASS" if ok else "FAIL", f"{url}: {body.get('version_tag', body.get('error'))}", subs)
