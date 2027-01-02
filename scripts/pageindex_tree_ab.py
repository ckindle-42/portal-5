"""TRIAL_T002 A/B harness: PageIndex tree RAG vs the incumbent fusion retrieval — receipt plus blind X/Y package."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import random
import re
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from portal.platform.uv_tool import find_uv

try:
    import rag_retrieval_eval as rre  # type: ignore[import-not-found]  # run as a file from scripts/
except ImportError:  # run as a module from the repo root
    import scripts.rag_retrieval_eval as rre

# Kept in sync with scripts/pageindex_tree_arm.py (run under the other venv).
_CITE_RE = re.compile(r"<cite\s([^<>]*?)/?>")
_ATTR_RE = re.compile(r"""\b(\w+)=(["'])(.*?)\2""", re.S)

_SYSTEM = (
    "You answer questions using only the numbered sources provided.\n"
    "- Each source header gives FILE (the PDF's file name) and PAGE "
    '(its 1-indexed page number, or "unknown").\n'
    "- After each factual claim, immediately append its citation exactly as: "
    '<cite doc="FILE" page="PAGE"/>.\n'
    '- Never cite a source whose PAGE is "unknown", and never invent a FILE '
    "or PAGE.\n"
    "- If the sources do not contain the answer, reply exactly: "
    '"The provided sources do not contain the answer."\n'
    "- One short paragraph; no preamble."
)


def _citations(text: str) -> list[dict[str, Any]]:
    """Deduped (document, page) pairs from ``<cite .../>`` tags, page as written."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for m in _CITE_RE.finditer(text):
        attrs = {g[0].lower(): g[2] for g in _ATTR_RE.findall(m.group(1))}
        doc = (attrs.get("doc") or "").strip()
        try:
            page = int(str(attrs.get("page") or "").split("-")[0])
        except ValueError:
            continue
        if not doc or page < 1 or (doc, page) in seen:
            continue
        seen.add((doc, page))
        out.append({"document": Path(doc).name, "page": page})
    return out


def _ensure_pageindex_venv(venv_dir: Path, spec: str, fresh: bool) -> dict[str, Any]:
    """Idempotent isolated-venv bootstrap; the portal venv is never touched."""
    uv = find_uv()
    if uv is None:
        return {"status": "error: uv is not installed on this host"}
    py = venv_dir / "bin" / "python"
    if py.exists() and not fresh:
        info: dict[str, Any] = {"status": "ok", "venv": str(venv_dir), "bootstrapped": False}
    else:
        if fresh and venv_dir.exists():
            shutil.rmtree(venv_dir)
        venv_dir.parent.mkdir(parents=True, exist_ok=True)
        for cmd in (
            [uv, "venv", "--python", "3.12", str(venv_dir)],
            [uv, "pip", "install", "--python", str(py), spec],
        ):
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603
            if proc.returncode != 0:
                return {
                    "status": f"error: {' '.join(cmd[:2])} failed",
                    "stderr_tail": proc.stderr[-800:],
                }
        info = {"status": "ok", "venv": str(venv_dir), "bootstrapped": True}
    ver = subprocess.run(  # noqa: S603
        [str(py), "-c", "import importlib.metadata as m; print(m.version('pageindex'))"],
        capture_output=True,
        text=True,
        check=False,
    )
    info["installed_version"] = ver.stdout.strip() or f"unknown ({ver.stderr.strip()[:120]})"
    return info


def _context_block(results: list[dict[str, Any]]) -> str:
    """Numbered sources for the incumbent answer call; page as stored, 1-indexed."""
    lines = []
    for i, r in enumerate(results, 1):
        page = r.get("page")
        page_s = str(page + 1) if isinstance(page, int) and page >= 0 else "unknown"
        text = r.get("text") or "[page image — no extractable text]"
        lines.append(f"[{i}] FILE={Path(str(r.get('source_file', ''))).name} PAGE={page_s}\n{text}")
    return "Sources:\n" + "\n\n".join(lines)


def _answer(question: str, results: list[dict[str, Any]], llm: dict[str, str]) -> dict[str, Any]:
    """One answer call over the incumbent's retrieved context."""
    t0 = time.monotonic()
    payload = {
        "model": llm["model"],
        "temperature": 0.0,
        "messages": [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": f"{_context_block(results)}\n\nQuestion: {question}"},
        ],
    }
    resp = httpx.post(
        f"{llm['base_url'].rstrip('/')}/chat/completions",
        json=payload,
        headers={"Authorization": f"Bearer {llm['api_key']}"},
        timeout=600.0,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"].get("content") or ""
    return {
        "answer": content,
        "citations": _citations(content),
        "seconds": round(time.monotonic() - t0, 2),
    }


def _select_queries(
    qset: list[dict[str, Any]], categories: str, prefixes: str
) -> list[dict[str, Any]]:
    cats = {c.strip() for c in categories.split(",") if c.strip()}
    prefs = tuple(p.strip() for p in prefixes.split(",") if p.strip())
    return [
        q
        for q in qset
        if (not cats or q.get("category") in cats)
        and (not prefs or any(q["id"].startswith(p) for p in prefs))
    ]


def _cited_gold(
    cites: list[dict[str, Any]], targets: list[str], gold_page0: int | None
) -> dict[str, bool]:
    """Gold cited? ``gold_page0`` is 0-indexed; both arms write 1-indexed pages, so compare minus one."""
    names = {Path(t).name for t in targets} | {Path(t).stem for t in targets}
    file_hit = page_hit = False
    for c in cites:
        name = Path(c["document"]).name
        if name not in names and Path(name).stem not in names:
            continue
        file_hit = True
        if gold_page0 is None or c["page"] - 1 == gold_page0:
            page_hit = True
    return {"file": file_hit, "page": page_hit}


def _base_row(q: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": q["id"],
        "category": q["category"],
        "question": q["query"],
        "gold": {
            "target_file": q["target_file"],
            "target_page0": q.get("target_page"),
            "also_accept": q.get("also_accept", []),
        },
    }


async def _search_with_retry(rm: Any, kb_id: str, query: str, top_k: int) -> list[dict[str, Any]]:
    for attempt in range(4):  # tolerate a VL-server restart mid-run
        try:
            results: list[dict[str, Any]] = await rre._search(rm, kb_id, query, top_k=top_k)
            return results
        except RuntimeError as exc:
            if attempt == 3 or "unavailable" not in str(exc):
                raise
            await asyncio.sleep(10)
    raise RuntimeError("search retry exhausted")


async def _incumbent_rows(
    a: argparse.Namespace, qset: list[dict[str, Any]], llm: dict[str, str]
) -> tuple[list[dict[str, Any]], dict[str, Any], float, str | None]:
    """Arm A: ingest, retrieve, answer. Rows carry the ``incumbent`` field."""
    rows: list[dict[str, Any]] = []
    ingest: dict[str, Any] = {}
    ingest_wall = 0.0
    os.environ.setdefault("VL_RETRIEVAL_URL", "http://localhost:8946/vl")
    # the N-28 guard exists for callers over HTTP; here the operator names the corpus on the CLI
    os.environ.setdefault("PORTAL5_KB_INGEST_ROOTS", str(Path(a.corpus).resolve()))
    Path(a.lance_dir).mkdir(parents=True, exist_ok=True)
    try:
        import portal.modules.research.tools.rag_multimodal as rm

        rre._store.LANCE_DIR = a.lance_dir
        rre._store.RAG_DIR = os.path.join(a.lance_dir, "rag")
        rre._store._db = None
        rm._PAGES_DIR = Path(a.lance_dir) / "rag_pages"
        kb_path = Path(a.lance_dir) / "rag" / f"kb_{a.kb_id}.lance"
        # A stamp is written only when an ingest finished; a KB left behind by a failed
        # ingest (the 2026-12-10 media-root 503 wrote text chunks and no visual rows) is
        # not a reusable index, and reusing it would silently empty the incumbent arm.
        complete = kb_path.exists() and rre._store.read_stamp(a.kb_id) is not None
        if not (a.reuse and complete):
            t0 = time.monotonic()
            ingest = await rre._ingest(rm, a.kb_id, Path(a.corpus))
            ingest_wall = round(time.monotonic() - t0, 1)
        else:
            ingest = {"skipped": True}
    except Exception as exc:  # noqa: BLE001 — a broken arm is a recorded finding
        err = f"ingest: {type(exc).__name__}: {exc}"
        return (
            [dict(_base_row(q), incumbent={"error": err}) for q in qset],
            ingest,
            ingest_wall,
            err,
        )
    if ingest.get("error"):  # kb_ingest reports failure in-band, it does not raise
        err = f"ingest: {ingest['error']}"
        return (
            [dict(_base_row(q), incumbent={"error": err}) for q in qset],
            ingest,
            ingest_wall,
            err,
        )

    for q in qset:
        targets = [q["target_file"], *q.get("also_accept", [])]
        row = _base_row(q)
        try:
            results = await _search_with_retry(rm, a.kb_id, q["query"], a.top_k)
        except Exception as exc:  # noqa: BLE001
            row["incumbent"] = {"error": f"search: {type(exc).__name__}: {exc}"}
            rows.append(row)
            continue
        rank = rre._rank_of(results, targets, q.get("target_page"), q["category"])
        part: dict[str, Any] = {
            "rank": rank,
            "hit@1": rank == 1,
            "hit@5": bool(rank and rank <= 5),
            "top": [
                (r.get("kind"), Path(str(r.get("source_file", ""))).name, r.get("page"))
                for r in results[:3]
            ],
        }
        try:
            part.update(_answer(q["query"], results, llm))
        except Exception as exc:  # noqa: BLE001
            part["error"] = f"answer: {type(exc).__name__}: {exc}"
        row["incumbent"] = part
        rows.append(row)
    return rows, ingest, ingest_wall, None


def _pageindex_arm(
    a: argparse.Namespace, qset: list[dict[str, Any]], pdfs: list[Path]
) -> dict[str, Any]:
    """Arm B: bootstrap the isolated venv, then run the PageIndex arm subprocess."""
    venv = _ensure_pageindex_venv(a.pageindex_venv, a.pageindex_spec, a.fresh_venv)
    if venv["status"] != "ok":
        return {"status": "error", "stage": "venv-bootstrap", **venv}
    a.work_dir.mkdir(parents=True, exist_ok=True)
    job_path = a.work_dir / "job.json"
    res_path = a.work_dir / "arm_b_result.json"
    res_path.unlink(missing_ok=True)
    job = {
        "corpus": str(a.corpus),
        "pdfs": [str(p) for p in pdfs],
        "questions": [{"id": q["id"], "query": q["query"]} for q in qset],
        "llm": {"model": a.llm_model, "base_url": a.llm_base_url},
        "storage": str(a.pageindex_storage),
        "optimize": a.pageindex_optimize,
        "max_turns": a.pageindex_max_turns,
        "reuse": a.reuse,
        # Keyed into the stored doc's metadata: a reused tree must be one this config built.
        "index_key": {
            "model": a.llm_model,
            "optimize": a.pageindex_optimize or "sdk-default",
            "pageindex": venv.get("installed_version") or "unknown",
        },
    }
    job_path.write_text(json.dumps(job, indent=2), encoding="utf-8")
    proc = subprocess.run(  # noqa: S603
        [
            str(a.pageindex_venv / "bin" / "python"),
            str(Path(__file__).resolve().parent / "pageindex_tree_arm.py"),
            "--job",
            str(job_path),
            "--out",
            str(res_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if res_path.is_file():
        arm_b: dict[str, Any] = json.loads(res_path.read_text(encoding="utf-8"))
        arm_b["returncode"] = proc.returncode
        if proc.returncode != 0:
            arm_b["stderr_tail"] = proc.stderr[-1200:]
        return arm_b
    return {
        "status": "error",
        "stage": "subprocess",
        "returncode": proc.returncode,
        "stderr_tail": proc.stderr[-1200:],
        "stdout_tail": proc.stdout[-400:],
        "venv": venv,
    }


def _merge(incumbent_rows: list[dict[str, Any]], arm_b: dict[str, Any]) -> list[dict[str, Any]]:
    """Attach the PageIndex row and the per-question diff to every incumbent row."""
    by_id = {r["id"]: r for r in arm_b.get("rows", [])}
    for row in incumbent_rows:
        b = by_id.get(row["id"], {"error": "pageindex arm produced no row"})
        row["pageindex"] = {k: b[k] for k in ("answer", "citations", "seconds", "error") if k in b}
        gold = row.get("gold", {})
        targets = [gold.get("target_file", ""), *(gold.get("also_accept") or [])]
        targets = [t for t in targets if t]
        page0 = gold.get("target_page0")
        inc_cites = row.get("incumbent", {}).get("citations") or []
        pg_cites = b.get("citations") or []
        row["diff"] = {
            "cited_gold": {
                "incumbent": _cited_gold(inc_cites, targets, page0),
                "pageindex": _cited_gold(pg_cites, targets, page0),
            },
            "shared_citations": sorted(
                [
                    [doc, page]
                    for doc, page in {(c["document"], c["page"]) for c in inc_cites}
                    & {(c["document"], c["page"]) for c in pg_cites}
                ]
            ),
            "answers_identical": _answers_identical(row, b),
        }
    return incumbent_rows


def _answers_identical(row: dict[str, Any], b: dict[str, Any]) -> bool | None:
    inc = row.get("incumbent", {}).get("answer")
    pg = b.get("answer")
    if not isinstance(inc, str) or not isinstance(pg, str):
        return None

    def norm(t: str) -> str:
        return re.sub(r"\s+", " ", _CITE_RE.sub(" ", t)).strip().lower()

    return norm(inc) == norm(pg)


def _rate(values: list[Any]) -> float | None:
    return round(sum(bool(v) for v in values) / len(values), 3) if values else None


def _summary(
    rows: list[dict[str, Any]], arm_b: dict[str, Any], ingest: dict[str, Any], ingest_wall: float
) -> dict[str, Any]:
    def arm_stats(arm: str) -> dict[str, Any]:
        answered = [r[arm] for r in rows if "answer" in r.get(arm, {})]
        failed = [r[arm] for r in rows if "error" in r.get(arm, {})]
        cited = [
            r["diff"]["cited_gold"][arm] for r in rows if "diff" in r and "answer" in r.get(arm, {})
        ]
        return {
            "answered": len(answered),
            "errors": len(failed),
            # rates over answered questions; answered/n_questions is the miss side
            "cited_gold_file": _rate([c["file"] for c in cited]),
            "cited_gold_page": _rate([c["page"] for c in cited]),
            "answer_wall_s": round(sum(float(x.get("seconds", 0.0)) for x in answered), 1),
        }

    # rows whose search ran: a gold miss is rank None and counts as a miss here
    ranked = [r["incumbent"] for r in rows if "rank" in r.get("incumbent", {})]
    indexing = arm_b.get("indexing") or []
    return {
        "n_questions": len(rows),
        "incumbent": {
            **arm_stats("incumbent"),
            "retrieval": {
                "hit@1": _rate([r["hit@1"] for r in ranked]),
                "hit@5": _rate([r["hit@5"] for r in ranked]),
                "mrr": _rate([1.0 / r["rank"] if r["rank"] else 0.0 for r in ranked]),
            },
            "ingest": ingest,
        },
        "pageindex": {
            **arm_stats("pageindex"),
            "indexing": {
                "indexed": sum(1 for r in indexing if r.get("action") == "indexed"),
                "reused": sum(1 for r in indexing if r.get("action") == "reused"),
                "errors": sum(1 for r in indexing if r.get("action") == "error"),
                "wall_s": round(sum(float(r.get("seconds", 0.0)) for r in indexing), 1),
            },
            "wall_s": arm_b.get("wall_s"),
            "status": arm_b.get("status"),
        },
        "timings_s": {"incumbent_ingest": ingest_wall},
        "shared_citation_questions": sum(
            1 for r in rows if r.get("diff", {}).get("shared_citations")
        ),
        "answers_identical": sum(1 for r in rows if r.get("diff", {}).get("answers_identical")),
    }


def _blind(rows: list[dict[str, Any]], seed: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """X/Y labels randomised per question; the arm mapping lives only in the key."""
    rng = random.Random(seed)
    questions: list[dict[str, Any]] = []
    key: dict[Any, dict[str, str]] = {}
    for row in rows:
        flip = rng.random() < 0.5
        labels = {"incumbent": "X" if flip else "Y", "pageindex": "Y" if flip else "X"}
        answers = {}
        for arm, label in labels.items():
            entry = row.get(arm, {})
            answers[label] = {
                k: entry[k] for k in ("answer", "citations", "seconds", "error") if k in entry
            }
        questions.append(
            {
                "id": row.get("id"),
                "question": row.get("question"),
                "gold": row.get("gold"),
                "answers": answers,
            }
        )
        key[row.get("id")] = {v: k for k, v in labels.items()}
    package: dict[str, Any] = {
        "brief": "TRIAL_T002_pageindex-tree-rag",
        "grading": "blind: X/Y per question; arm mapping only in the key file",
        "questions": questions,
    }
    return package, key


def _git_rev() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10
        )
        return out.stdout.strip()
    except Exception:  # noqa: BLE001 — provenance is best-effort, never fatal
        return "unknown"


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python scripts/pageindex_tree_ab.py")
    ap.add_argument("corpus", type=Path, help="directory of PDFs (any nesting)")
    ap.add_argument(
        "queries", type=Path, help="labelled query yaml (e.g. rag_eval_corpus/queries.yaml)"
    )
    ap.add_argument(
        "--llm-model",
        required=True,
        help="chat model both arms answer with (no default: backends.yaml)",
    )
    ap.add_argument("--llm-base-url", default="http://localhost:11434/v1")
    ap.add_argument("--llm-api-key", default=os.environ.get("PAGEINDEX_AB_LLM_API_KEY", "local"))
    ap.add_argument("--categories", default="", help="comma-list, e.g. prose_only")
    ap.add_argument(
        "--id-prefix", default="", help="comma-list of id prefixes, e.g. prose-,mixed-cip"
    )
    ap.add_argument("--top-k", type=int, default=10)
    ap.add_argument("--lance-dir", default=None, help="LanceDB dir (default: work-dir/lance)")
    ap.add_argument("--kb-id", default="pageindexAb")
    ap.add_argument(
        "--reuse",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="reuse the LanceDB kb and the PageIndex store, keyed by document sha "
        "(--no-reuse forces a fresh index in both arms)",
    )
    ap.add_argument("--work-dir", type=Path, default=Path("coding_task/scratch/pageindex_ab"))
    ap.add_argument(
        "--out", type=Path, default=None, help="receipt (default: work-dir/receipt.json)"
    )
    ap.add_argument("--blind-out", type=Path, default=None)
    ap.add_argument("--key-out", type=Path, default=None)
    ap.add_argument("--blind-seed", type=int, default=20261210)
    ap.add_argument("--pageindex-spec", default="pageindex>=0.8.9")
    ap.add_argument("--pageindex-venv", type=Path, default=None)
    ap.add_argument("--fresh-venv", action="store_true")
    ap.add_argument("--pageindex-storage", type=Path, default=None)
    ap.add_argument("--pageindex-optimize", default="", choices=["", "full", "merge", "off"])
    ap.add_argument("--pageindex-max-turns", type=int, default=None)
    a = ap.parse_args(argv)
    # Every path a later run must find again is absolute: a relative store resolves against
    # the process cwd, so a run from another directory silently starts from an empty one.
    a.work_dir = a.work_dir.resolve()
    a.work_dir.mkdir(parents=True, exist_ok=True)
    a.out = (a.out or a.work_dir / "receipt.json").resolve()
    a.blind_out = (a.blind_out or a.work_dir / "blind.json").resolve()
    a.key_out = (a.key_out or a.work_dir / "blind_key.json").resolve()
    a.pageindex_venv = (a.pageindex_venv or a.work_dir / "venv-pageindex").resolve()
    a.pageindex_storage = (a.pageindex_storage or a.work_dir / "store").resolve()
    a.lance_dir = str(Path(a.lance_dir).resolve() if a.lance_dir else a.work_dir / "lance")
    os.environ["PAGEINDEX_AB_LLM_API_KEY"] = a.llm_api_key
    return a


async def main(argv: list[str] | None = None) -> int:
    a = _parse_args(argv)
    llm = {"model": a.llm_model, "base_url": a.llm_base_url, "api_key": a.llm_api_key}

    if not a.corpus.is_dir():
        raise SystemExit(f"corpus dir not found: {a.corpus}")
    pdfs = sorted(p for p in a.corpus.glob("**/*.pdf") if p.is_file())
    if not pdfs:
        raise SystemExit(f"no PDFs under {a.corpus}")
    qset = _select_queries(
        yaml.safe_load(a.queries.read_text(encoding="utf-8"))["queries"], a.categories, a.id_prefix
    )
    if not qset:
        raise SystemExit("no queries match --categories/--id-prefix")

    started = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    incumbent_rows, ingest, ingest_wall, arm_a_error = await _incumbent_rows(a, qset, llm)
    arm_b = _pageindex_arm(a, qset, pdfs)
    rows = _merge(incumbent_rows, arm_b)
    blind, key = _blind(rows, a.blind_seed)
    summary = _summary(rows, arm_b, ingest, ingest_wall)

    a.blind_out.write_text(json.dumps(blind, indent=2), encoding="utf-8")
    a.key_out.write_text(json.dumps(key, indent=2), encoding="utf-8")
    row_errors = sum(
        1 for r in rows for arm in ("incumbent", "pageindex") if "error" in r.get(arm, {})
    )
    receipt = {
        "brief": "TRIAL_T002_pageindex-tree-rag",
        "generated": started,
        "git_rev": _git_rev(),
        "host": {"platform": platform.platform(), "machine": platform.machine()},
        "llm": {
            "model": a.llm_model,
            "base_url": a.llm_base_url,
            "api_key": "supplied" if a.llm_api_key != "local" else "default",
        },
        "corpus": {"dir": str(a.corpus), "pdfs": len(pdfs)},
        "paths": {
            "work_dir": str(a.work_dir),
            "lance_dir": a.lance_dir,
            "pageindex_storage": str(a.pageindex_storage),
            "reuse": a.reuse,
        },
        "queries": {
            "file": str(a.queries),
            "n": len(qset),
            "categories": a.categories,
            "id_prefix": a.id_prefix,
        },
        "incumbent_arm_a_error": arm_a_error,
        "ingest_roots_env": os.environ.get("PORTAL5_KB_INGEST_ROOTS"),
        "pageindex_arm": arm_b,
        "blind": {"path": str(a.blind_out), "key_path": str(a.key_out), "seed": a.blind_seed},
        "rows": rows,
        "summary": summary,
        "row_errors": row_errors,
    }
    a.out.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"[pageindex_ab] receipt: {a.out}")
    print(f"[pageindex_ab] blind: {a.blind_out} key: {a.key_out}")
    ok = not arm_a_error and arm_b.get("status") == "ok" and row_errors == 0
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
