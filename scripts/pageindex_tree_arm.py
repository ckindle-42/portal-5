"""PageIndex local-mode arm for scripts/pageindex_tree_ab.py; runs under the isolated pageindex venv, never the portal venv."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

# The tag shape the SDK's frozen citation prompt asks the model to write.
_CITE_RE = re.compile(r"<cite\s([^<>]*?)/?>")
_ATTR_RE = re.compile(r"""\b(\w+)=(["'])(.*?)\2""", re.S)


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


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _index_key(model: str, optimize: str) -> dict[str, Any]:
    """What regenerates a tree: the summary model, the optimize mode, the SDK build."""
    try:
        from importlib.metadata import version

        sdk = version("pageindex")
    except Exception:  # noqa: BLE001 — an unreadable version must not stop a run
        sdk = "unknown"
    return {"model": model, "optimize": optimize or "sdk-default", "pageindex": sdk}


def _not_reused(
    reuse: bool,
    hit: dict[str, Any] | None,
    meta: dict[str, Any],
    sha: str,
    index_key: dict[str, Any],
) -> str:
    """Why an existing store entry was not reused — the receipt must say which."""
    if not reuse:
        return "reuse disabled"
    if hit is None:
        return "no stored doc"
    if meta.get("sha256") != sha:
        return "sha changed"
    if meta.get("index") != index_key:
        return "index config changed"
    return "unknown"


def _index_corpus(
    client: Any, pdfs: list[Path], reuse: bool, index_key: dict[str, Any]
) -> tuple[list[str], list[dict[str, Any]]]:
    """Index every corpus PDF, reusing a stored doc whose sha256 and index config match."""
    stored = client.list_documents(limit=10000).get("documents", [])
    existing = {d.get("name"): d for d in stored}
    doc_ids: list[str] = []
    rows: list[dict[str, Any]] = []
    for pdf in pdfs:
        t0 = time.monotonic()
        sha = _sha256(pdf)
        hit = existing.get(pdf.name)
        meta = (hit or {}).get("metadata") or {}
        same = hit is not None and meta.get("sha256") == sha and meta.get("index") == index_key
        try:
            if reuse and same and hit is not None:
                doc_ids.append(hit["id"])
                rows.append({"file": pdf.name, "action": "reused", "doc_id": hit["id"]})
            else:
                if hit:  # stale store entry: replace, never index the same name twice
                    client.delete_document(hit["id"])
                res = client.submit_document(str(pdf), metadata={"sha256": sha, "index": index_key})
                doc_id = res.get("doc_id") or res.get("id")
                doc_ids.append(doc_id)
                rows.append(
                    {
                        "file": pdf.name,
                        "action": "indexed",
                        "doc_id": doc_id,
                        "why": _not_reused(reuse, hit, meta, sha, index_key),
                        "usage": res.get("usage"),
                    }
                )
        except Exception as exc:  # noqa: BLE001 — one bad PDF must not end the run
            rows.append(
                {"file": pdf.name, "action": "error", "error": f"{type(exc).__name__}: {exc}"}
            )
        rows[-1]["seconds"] = round(time.monotonic() - t0, 2)
    return doc_ids, rows


def _chat_rows(
    client: Any, doc_ids: list[str], questions: list[dict[str, Any]], max_turns: int | None
) -> list[dict[str, Any]]:
    """One cited answer per question across the corpus docs; errors recorded, never raised."""
    if not doc_ids:
        return [
            {"id": q["id"], "error": "no documents indexed — chat skipped", "seconds": 0.0}
            for q in questions
        ]
    rows: list[dict[str, Any]] = []
    for q in questions:
        t0 = time.monotonic()
        try:
            answer = client.chat(q["query"], doc_id=doc_ids, citations="page", max_turns=max_turns)
            text = answer if isinstance(answer, str) else str(answer)
            rows.append(
                {
                    "id": q["id"],
                    "answer": text,
                    "citations": _citations(text),
                    "seconds": round(time.monotonic() - t0, 2),
                }
            )
        except Exception as exc:  # noqa: BLE001 — record, keep answering the rest
            rows.append(
                {
                    "id": q["id"],
                    "error": f"{type(exc).__name__}: {exc}",
                    "seconds": round(time.monotonic() - t0, 2),
                }
            )
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pageindex_tree_arm")
    ap.add_argument("--job", type=Path, required=True, help="JSON job from pageindex_tree_ab")
    ap.add_argument("--out", type=Path, required=True, help="JSON result for the parent")
    args = ap.parse_args(argv)
    job = json.loads(args.job.read_text(encoding="utf-8"))

    from pageindex import PageIndexClient  # type: ignore[import-not-found]  # isolated venv only

    started = time.monotonic()
    api_key = os.environ.get("PAGEINDEX_AB_LLM_API_KEY") or "local"
    backend = {"api_base": job["llm"]["base_url"], "api_key": api_key}
    # LiteLLM needs a provider prefix; a local OpenAI-compatible server is "openai/<id>".
    model = job["llm"]["model"]
    if job["llm"]["base_url"] and not model.startswith("openai/"):
        model = f"openai/{model}"
    index_conf: dict[str, Any] = {
        "model": model,
        "storage_path": job["storage"],
        "backend": backend,
    }
    if job.get("optimize"):
        index_conf["optimize"] = job["optimize"]
    client = PageIndexClient(index=index_conf, chat={"model": model, "backend": backend})

    doc_ids, index_rows = _index_corpus(
        client,
        [Path(p) for p in job["pdfs"]],
        job.get("reuse", True),
        job.get("index_key") or {},
    )
    rows = _chat_rows(client, doc_ids, job["questions"], job.get("max_turns"))

    errors = [r for r in rows if "error" in r] + [
        r for r in index_rows if r.get("action") == "error"
    ]
    result = {
        "arm": "pageindex",
        "status": "ok" if not errors else "incomplete",
        "config": {
            "model": job["llm"]["model"],
            "base_url": job["llm"]["base_url"],
            "api_key": "supplied" if os.environ.get("PAGEINDEX_AB_LLM_API_KEY") else "default",
            "optimize": job.get("optimize") or "sdk-default",
            "max_turns": job.get("max_turns"),
            "reuse": job.get("reuse", True),
            "storage": job["storage"],
            "index_key": job.get("index_key") or {},
        },
        "indexing": index_rows,
        "doc_ids": doc_ids,
        "rows": rows,
        "errors": len(errors),
        "wall_s": round(time.monotonic() - started, 1),
    }
    args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    indexed = sum(1 for r in index_rows if r["action"] == "indexed")
    print(
        f"[pageindex_arm] status={result['status']} indexed={indexed} "
        f"reused={sum(1 for r in index_rows if r['action'] == 'reused')} "
        f"rows={len(rows)} errors={len(errors)} wall_s={result['wall_s']}"
    )
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
