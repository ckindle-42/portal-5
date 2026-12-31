"""Retrieval pipeline — the composition (SEAM V1 P3).

``rag_multimodal`` is one composition of the stage library; the compliance
engine (P7) is a second. A ``Composition`` bundles the store accessors, the VL
service client, the content stages, and the tuning config; the four entry
points — ``ingest_document`` / ``search`` / ``search_all`` / ``reindex`` — are
free functions over it.

The bodies are lifted verbatim from ``rag_multimodal``'s ``_ingest`` / ``_search``
/ ``_search_all`` / ``reindex_all``. What changed:

* the HTTP concern (parse ``request.json()``, wrap in ``JSONResponse``, map
  errors to 503/500/404) stays in the route handlers — these functions take
  plain args and either return a dict or raise;
* ``UnknownKBError`` is raised where ``_search`` returned an in-body 404;
* ``search_all`` swallows a per-KB failure to ``[]`` exactly as the old code did
  (it parsed ``_search``'s own 503 body and read ``results`` as missing).
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from portal.platform.retrieval import fusion as _fusion
from portal.platform.retrieval.store import table_names, vector_dim

logger = logging.getLogger(__name__)

_DEFAULT_SUFFIXES = (
    ".md",
    ".txt",
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
    ".html",
    ".htm",
    ".epub",
)


class UnknownKBError(Exception):
    """No text or visual table exists for the requested kb_id."""

    def __init__(self, kb_id: str):
        super().__init__(f"unknown kb_id '{kb_id}'")
        self.kb_id = kb_id


@dataclass
class Composition:
    """One wiring of the retrieval stages. ``rag_multimodal`` builds the default;
    a second consumer builds its own with different tables / config."""

    name: str
    # store
    get_db: Callable[[], Any]
    text_table: Callable[..., Any]
    visual_table: Callable[..., Any]
    tname: Callable[[str], str]
    vname: Callable[[str], str]
    list_kbs: Callable[[], list[str]]
    read_stamp: Callable[[str], dict[str, Any] | None]
    write_stamp: Callable[..., None]
    assert_embedding_space: Callable[..., None]
    # embedding service
    vl_model_id: Callable[[], Awaitable[tuple[str, int]]]
    vl_embed: Callable[..., Awaitable[list[float]]]
    vl_embed_batch: Callable[[list[dict[str, Any]]], Awaitable[list[list[float]]]]
    vl_rerank: Callable[..., Awaitable[list[dict[str, Any]]]]
    unavailable_error: type[BaseException]
    # content stages
    chunk: Callable[..., list[tuple[int, int, str, int, str]]]
    read_text: Callable[[Path], Awaitable[str]]
    render_pages: Callable[..., list[tuple[int, str]]]
    figure_pages: Callable[..., list[tuple[int, str]]]
    transcribe_page: Callable[[str], Awaitable[str]]
    # config
    pages_dir: Path
    fusion_mode: str = "text_gate"
    transcribe_figures: bool = False
    table_prefix: str = "kb_"
    file_suffixes: tuple[str, ...] = _DEFAULT_SUFFIXES
    stage_set: dict[str, Any] = field(default_factory=dict)
    # SUBSTRATE_MIGRATION_V1 P3 — stages that each invalidate an index:
    read_document: Callable[[Path], Awaitable[tuple[str, Any | None]]] | None = None  # P3.2
    visual_scope: str = "all"  # P3.1 — "all" | "figures"
    contextualize: bool = False  # P3.4 — embed heading path + text
    fts: bool = False  # P3.3 — BM25 sparse arm


# ── ingest ────────────────────────────────────────────────────────────────────
async def _ingest_text(comp: Composition, ttbl: Any, kb_id: str, f: Path, rel: str) -> int:
    doc = None
    if comp.read_document is not None:
        text, doc = await comp.read_document(f)
    else:
        text = await comp.read_text(f)
    chunks = list(comp.chunk(text, doc))
    if not chunks:
        return 0
    # P3.4 (O6): what gets embedded may include the heading path; what is stored
    # and returned is always the raw chunk text.
    embed_texts = [
        f"{hd}\n\n{ct}" if (comp.contextualize and hd) else ct for _, _, ct, _, hd in chunks
    ]
    vecs = await comp.vl_embed_batch([{"text": t} for t in embed_texts])
    rows = [
        {
            "chunk_id": hashlib.sha1(f"{kb_id}|{f}|{idx}".encode()).hexdigest(),
            "kb_id": kb_id,
            "source_file": rel,
            "chunk_index": idx,
            "text": ct,
            "vector": vec,
            "char_start": cs,
            "char_end": ce,
            "page": pg,
            "headings": hd,
            "ingested_at": time.time(),
        }
        for idx, ((cs, ce, ct, pg, hd), vec) in enumerate(zip(chunks, vecs, strict=True))
    ]
    ttbl.add(rows)
    return len(rows)


async def _ingest_pages(
    comp: Composition, vtbl: Any, kb_id: str, f: Path, rel: str
) -> tuple[int, list[tuple[int, str]]]:
    pages = comp.render_pages(str(f), comp.pages_dir / kb_id)
    if not pages:
        return 0, pages
    # P3.1 (O7): under "figures" scope only the figure pages are VL-embedded into
    # the visual arm — a prose page then lives in the text arm alone. The full
    # rendered list is still returned so the S0 transcript pass sees every page.
    to_index = comp.figure_pages(pages) if comp.visual_scope == "figures" else pages
    if not to_index:
        return 0, pages
    vecs = await comp.vl_embed_batch([{"image_path": img} for _, img in to_index])
    rows = [
        {
            "chunk_id": hashlib.sha1(f"{kb_id}|{f}|p{page_no}".encode()).hexdigest(),
            "kb_id": kb_id,
            "source_file": rel,
            "page": page_no,
            "image_path": img,
            "vector": vec,
            "ingested_at": time.time(),
        }
        for (page_no, img), vec in zip(to_index, vecs, strict=True)
    ]
    vtbl.add(rows)
    return len(rows), pages


async def _ingest_page_transcripts(
    comp: Composition, ttbl: Any, kb_id: str, f: Path, rel: str, pages: list[tuple[int, str]]
) -> int:
    figures = comp.figure_pages(pages)
    if not figures:
        return 0
    transcripts = [(pn, await comp.transcribe_page(img)) for pn, img in figures]
    keep = [(pn, t) for pn, t in transcripts if t]
    if not keep:
        return 0
    vecs = await comp.vl_embed_batch([{"text": t} for _, t in keep])
    rows = [
        {
            "chunk_id": hashlib.sha1(f"{kb_id}|{f}|figtext|p{pn}".encode()).hexdigest(),
            "kb_id": kb_id,
            "source_file": rel,
            "chunk_index": -1000 - pn,  # marks a figure transcript, not a prose chunk
            "text": f"[figure transcript, {rel} p{pn}]\n{t}",
            "vector": vec,
            "char_start": 0,
            "char_end": len(t),
            "ingested_at": time.time(),
        }
        for (pn, t), vec in zip(keep, vecs, strict=True)
    ]
    ttbl.add(rows)
    return len(rows)


async def ingest_document(
    comp: Composition, kb_id: str, source_dir: Path, rebuild: bool
) -> dict[str, Any]:
    """Text chunks + rendered PDF pages (+ figure transcripts) in one pass.
    Returns the kb_ingest response dict; raises ``comp.unavailable_error`` or
    any other exception for the handler to map."""
    import contextlib

    live_model, live_dim = await comp.vl_model_id()
    if not rebuild:
        comp.assert_embedding_space(kb_id, live_model, comp.stage_set or None, live_dim=live_dim)
    if rebuild:
        db = comp.get_db()
        for name in (comp.tname(kb_id), comp.vname(kb_id)):
            if name in table_names(db):
                # drop, not delete-rows: a stage change (P3) can change the
                # table schema (the docling chunker adds page / headings), and
                # `.add()` into a stale schema fails. A rebuild is a fresh table.
                with contextlib.suppress(Exception):
                    db.drop_table(name)
    ttbl = comp.text_table(kb_id, create=True)
    vtbl: Any = None
    candidates = sorted(
        (
            f
            for f in source_dir.rglob("*")
            if f.is_file() and f.suffix.lower() in comp.file_suffixes
        ),
        key=lambda p: str(p.relative_to(source_dir)),
    )
    files = candidates[:5000]
    chunks_added = pages_added = figtext_added = 0
    truncated_pdfs: list[dict[str, Any]] = []
    for f in files:
        rel = str(f.relative_to(source_dir))
        chunks_added += await _ingest_text(comp, ttbl, kb_id, f, rel)
        if f.suffix.lower() == ".pdf":
            if vtbl is None:
                vtbl = comp.visual_table(kb_id, create=True)
            n_pages, pages = await _ingest_pages(comp, vtbl, kb_id, f, rel)
            pages_added += n_pages
            if getattr(pages, "truncated", False):
                truncated_pdfs.append(
                    {
                        "source_file": rel,
                        "pages_read": len(pages),
                        "pages_total": getattr(pages, "total_pages", len(pages)),
                    }
                )
            if comp.transcribe_figures and pages:
                figtext_added += await _ingest_page_transcripts(comp, ttbl, kb_id, f, rel, pages)
    # P3.3 (O4): build the BM25 sparse index over the text arm, once, after the
    # rows are in. `fts_index` in the response reflects reality now — it was
    # hardcoded False while `create_fts_index` was never called.
    fts_built = False
    if comp.fts and chunks_added:
        with contextlib.suppress(Exception):
            ttbl.create_fts_index("text", replace=True)
            fts_built = True
    comp.write_stamp(kb_id, live_model, live_dim, comp.stage_set or None)
    return {
        "kb_id": kb_id,
        "files_ingested": len(files),
        "files_imported": len(files),
        "files_found": len(candidates),
        "files_skipped": len(candidates) - len(files),
        "chunks_added": chunks_added,
        "pages_added": pages_added,
        "figtext_added": figtext_added,
        "truncated_pdfs": truncated_pdfs,
        "fts_index": fts_built,
    }


def _assert_table_vector_space(
    comp: Composition, kb_id: str, tables: list[Any], live_dim: int, live_model: str
) -> None:
    """Raise, naming the KB and the fix, when a stored table's vectors are not in the live embedder's space."""
    mismatched = [
        f"{kind} vectors are {dim}-dimensional"
        for kind, tbl in tables
        if tbl is not None and (dim := vector_dim(tbl)) is not None and dim != live_dim
    ]
    if mismatched:
        raise comp.unavailable_error(
            f"KB '{kb_id}' cannot be searched: {' and '.join(mismatched)} but the "
            f"live embedder serves {live_dim}-d ('{live_model}'). Re-ingest this KB "
            f"(kb_ingest kb_id='{kb_id}' with rebuild=true); nothing was deleted."
        )


# ── search ────────────────────────────────────────────────────────────────────
async def search(
    comp: Composition, kb_id: str, query: str, top_k: int, *, where: str = ""
) -> dict[str, Any]:
    """RRF (or unified) fusion of text-chunk and page-image retrieval. Returns
    the kb_search response dict; raises ``UnknownKBError`` for a missing table and
    propagates VL errors.

    ``where`` (SUBSTRATE_PROPERTIES_V1 P2) is an optional pre-ranking filter —
    a SQL-ish predicate built by ``predicates.build`` and pushed into every
    search arm that can express it. The default is ``""``, so every existing
    caller is unaffected; a filter narrows the candidate pools BEFORE ranking
    instead of a consumer sieving the results afterwards. When set, the
    response carries ``filter_applied`` plus the per-arm ``filter_report`` (the
    visual arm reports a predicate its schema cannot express as not applied —
    a half-filtered fused list looks filtered, which is the failure this seam
    exists to prevent).
    """
    ttbl = comp.text_table(kb_id)
    vtbl = comp.visual_table(kb_id)
    if ttbl is None and vtbl is None:
        raise UnknownKBError(kb_id)
    live_model, live_dim = await comp.vl_model_id()
    comp.assert_embedding_space(kb_id, live_model, comp.stage_set or None, live_dim=live_dim)
    _assert_table_vector_space(
        comp, kb_id, [("text", ttbl), ("visual", vtbl)], live_dim, live_model
    )
    qvec = await comp.vl_embed(text=query, is_query=True)
    fused = await _fusion.fuse(
        comp.fusion_mode, ttbl, vtbl, query, qvec, top_k, comp.vl_rerank, where
    )
    out: dict[str, Any] = {
        "kb_id": kb_id,
        "query": query,
        "num_results": len(fused),
        "results": list(fused),
    }
    if where:
        out["filter_applied"] = where
        out["filter_report"] = dict(getattr(fused, "filter_report", {}))
    return out


async def search_all(comp: Composition, query: str, top_k: int) -> dict[str, Any]:
    """Merge every KB's results; each KB that cannot be searched is named in ``failed_kbs``."""
    merged: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    for kb_id in comp.list_kbs():
        try:
            body = await search(comp, kb_id, query, max(top_k, 3))
        except Exception as e:  # noqa: BLE001 — a per-KB failure names itself, search goes on
            failed.append({"kb_id": kb_id, "error": str(e)})
            body = {"results": []}
        for r in body.get("results", []):
            r["kb_id"] = kb_id
            merged.append(r)
    merged.sort(key=lambda r: -r.get("fused_score", 0))
    merged = merged[:top_k]
    out: dict[str, Any] = {"query": query, "num_results": len(merged), "results": merged}
    if failed:
        out["failed_kbs"] = failed
    return out


# ── reindex ───────────────────────────────────────────────────────────────────
def _embedding_schema(schema: Any, dim: int) -> Any:
    """Copy a stored table schema with its vector column in the live dimension."""
    import pyarrow as pa  # type: ignore[import-untyped]

    return pa.schema(
        [
            pa.field("vector", pa.list_(pa.float32(), dim), nullable=f.nullable)
            if f.name == "vector"
            else f
            for f in schema
        ]
    )


def _restore_interrupted_swaps(db: Any, prefix: str) -> None:
    names = list(table_names(db))
    for name in names:
        if not (name.startswith(prefix) and name.endswith("__reembed")):
            continue
        base = name[: -len("__reembed")]
        if base not in names:
            db.create_table(base, data=db.open_table(name).to_arrow())
        db.drop_table(name)


def _swap_staged(db: Any, name: str, rows: list[dict[str, Any]], schema: Any) -> None:
    """Build a verified ``<name>__reembed`` copy, then swap it in for ``name``."""
    import contextlib

    import pyarrow as pa

    staged = f"{name}__reembed"
    if staged in table_names(db):
        db.drop_table(staged)
    fields = set(schema.names)
    clean = [{k: v for k, v in r.items() if k in fields} for r in rows]
    try:
        st = db.create_table(staged, schema=schema)
        if clean:
            st.add(pa.Table.from_pylist(clean, schema=schema))
        got = st.count_rows()
        if got != len(rows):
            raise RuntimeError(f"{staged}: {got} rows staged, expected {len(rows)}")
        arrow = st.to_arrow()
    except Exception:
        with contextlib.suppress(Exception):
            db.drop_table(staged)
        raise
    db.drop_table(name)
    try:
        db.create_table(name, data=arrow)
    except Exception:
        with contextlib.suppress(Exception):
            db.create_table(name, data=arrow)
        raise
    db.drop_table(staged)


def _reindexed_text_rows(
    rows: list[dict[str, Any]], kb_id: str, vecs: list[list[float]], schema: Any
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r, vec in zip(rows, vecs, strict=True):
        row: dict[str, Any] = {
            "chunk_id": r.get("chunk_id") or hashlib.sha1(r["text"].encode()).hexdigest(),
            "kb_id": kb_id,
            "source_file": r.get("source_file") or "",
            "chunk_index": int(r.get("chunk_index") or 0),
            "text": r["text"],
            "vector": vec,
            "char_start": int(r.get("char_start") or 0),
            "char_end": int(r.get("char_end") or 0),
            "page": int(r["page"]) if r.get("page") is not None else -1,
            "headings": r.get("headings") or "",
            "ingested_at": r.get("ingested_at") or time.time(),
        }
        for name in schema.names:
            if name not in row and name in r:
                row[name] = r[name]
        out.append(row)
    return out


async def _reindex_visual(
    db: Any, comp: Composition, vt: str, kb_id: str, live_dim: int
) -> tuple[int, str]:
    orig = db.open_table(vt)
    rows = orig.search().limit(1_000_000).to_list()
    if len(rows) != orig.count_rows():
        return 0, (
            f"{orig.count_rows()} rows exceed the {len(rows)}-row read cap; "
            "page-image vectors left in the old space"
        )
    keep = [r for r in rows if r.get("image_path")]
    if len(keep) != len(rows):
        return 0, (
            f"{len(rows) - len(keep)} row(s) have no image_path; "
            "page-image vectors left in the old space"
        )
    vecs = await comp.vl_embed_batch([{"image_path": r["image_path"]} for r in keep])
    buf = [
        {
            "chunk_id": r.get("chunk_id")
            or hashlib.sha1(
                f"{kb_id}|{r.get('source_file') or ''}|p{r.get('page', -1)}".encode()
            ).hexdigest(),
            "kb_id": kb_id,
            "source_file": r.get("source_file") or "",
            "page": int(r["page"]) if r.get("page") is not None else -1,
            "image_path": r["image_path"],
            "vector": vec,
            "ingested_at": r.get("ingested_at") or time.time(),
        }
        for r, vec in zip(keep, vecs, strict=True)
    ]
    _swap_staged(db, vt, buf, _embedding_schema(orig.schema, live_dim))
    return len(buf), ""


async def reindex(comp: Composition) -> dict[str, Any]:
    """Re-embed each KB's text and page images; failed tables stay readable and are reported."""
    db = comp.get_db()
    live_model, live_dim = await comp.vl_model_id()
    _restore_interrupted_swaps(db, comp.table_prefix)
    done: dict[str, int] = {}
    errors: dict[str, str] = {}
    visual_done: dict[str, int] = {}
    visual_old: dict[str, str] = {}
    plen = len(comp.table_prefix)
    for t in [
        x
        for x in table_names(db)
        if x.startswith(comp.table_prefix)
        and not x.endswith("_visual")
        and not x.endswith("__reembed")
    ]:
        kb_id = t[plen:]
        orig = db.open_table(t)
        rows = orig.search().limit(1_000_000).to_list()
        if len(rows) != orig.count_rows():
            errors[kb_id] = (
                f"{orig.count_rows()} rows exceed the {len(rows)}-row read cap; "
                "table left unchanged"
            )
            continue
        keep = [r for r in rows if r.get("text")]
        if len(keep) != len(rows):
            errors[kb_id] = (
                f"{len(rows) - len(keep)} row(s) have no text to re-embed; table left unchanged"
            )
            continue
        try:
            vecs = await comp.vl_embed_batch([{"text": r["text"]} for r in rows])
            buf = _reindexed_text_rows(rows, kb_id, vecs, orig.schema)
            _swap_staged(db, t, buf, _embedding_schema(orig.schema, live_dim))
        except Exception as e:  # noqa: BLE001 — original table stays readable
            logger.warning("reindex: %s left unchanged: %s", t, e)
            errors[kb_id] = str(e)
            continue
        comp.write_stamp(kb_id, live_model, live_dim, comp.stage_set or None)
        done[kb_id] = len(buf)
    for vt in [
        x for x in table_names(db) if x.startswith(comp.table_prefix) and x.endswith("_visual")
    ]:
        kb_id = vt[plen : -len("_visual")]
        if kb_id in errors:
            visual_old[kb_id] = (
                f"page-image vectors left in the old space: text reindex failed ({errors[kb_id]})"
            )
            continue
        try:
            n, err = await _reindex_visual(db, comp, vt, kb_id, live_dim)
        except Exception as e:  # noqa: BLE001 — original visual table stays readable
            logger.warning("reindex: visual table %s left unchanged: %s", vt, e)
            visual_old[kb_id] = f"page-image vectors left in the old space: {e}"
            continue
        if err:
            logger.warning("reindex: %s: %s", vt, err)
            visual_old[kb_id] = err
        else:
            visual_done[kb_id] = n
    return {
        "reindexed_kbs": done,
        "reindex_errors": errors,
        "reindexed_visual_kbs": visual_done,
        "visual_tables_in_old_vector_space": visual_old,
    }
