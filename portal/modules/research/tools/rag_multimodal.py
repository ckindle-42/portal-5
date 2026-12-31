"""Portal 5 — Multimodal retrieval for the RAG MCP (replaces text-only retrieval).

TASK_RAG_VISUAL_OVERHAUL_V1 — the ComfyUI pattern: `kb_search` is multimodal by
default (RRF fusion of text-chunk and page-image retrieval), `kb_ingest` renders
PDF pages to images and embeds them alongside text chunks in one pass. Embeddings come
from EmbeddingGemma 2's VL-compatible surface (``VL_RETRIEVAL_URL``, :8946/vl); reranking
from the Qwen3-VL server on :8942, which that surface forwards to.

This module owns the `kb_ingest` / `kb_search` / `kb_search_all` routes. The
KB-lifecycle tools (`kb_list` / `kb_optimize` / `kb_versions` / `kb_restore`)
stay in `rag_mcp.py`. Tool contracts (args + response shapes) are preserved —
the multimodal behaviour is the new default backing, not a new interface.

TASK_RAG_COMPOSITION_SEAM_V1: the retrieval substrate — chunking, page
rendering, extraction, the VL client, the LanceDB store, and fusion — lives in
`portal.platform.retrieval`. This module is one *composition* of those stages
(`_composition()`), byte-identical to its pre-seam behaviour, plus the route
handlers and the S0 figure-transcription step. The compliance engine is a
second composition. Substrate *behaviour* changes are a separate per-KB
migration — see `unit-platform-retrieval`.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import re
import shutil
from pathlib import Path
from typing import Any, Protocol

import httpx
from starlette.responses import JSONResponse

from portal.platform.mcp_host import eval_scope
from portal.platform.mcp_host.logging_config import log_user_content
from portal.platform.retrieval import chunking as _chunking
from portal.platform.retrieval import embedding as _embedding
from portal.platform.retrieval import extraction as _extraction
from portal.platform.retrieval import fusion as _fusion
from portal.platform.retrieval import pages as _pages
from portal.platform.retrieval import pipeline as _pipeline
from portal.platform.retrieval import store as _store

logger = logging.getLogger(__name__)


class _JsonRequest(Protocol):
    """Minimal request surface the retrieval handlers read (their ``.json()``)."""

    async def json(self) -> Any: ...


# This module's own rendered-page directory (the stage library takes it as a
# parameter — pages.MAX_PAGES / FIGURE_PAGE_MAX_TEXT and the chunk / fusion
# tuning constants live in the library, not here).
_PAGES_DIR = Path(os.environ.get("RAG_PAGES_DIR", os.path.join(_store.LANCE_DIR, "rag_pages")))

# Re-exported for callers that still refer to these by this module's names.
_VLUnavailableError = _embedding.VLUnavailableError
_read_stamp = _store.read_stamp

# ── S0: figure-page transcription (Ollama vision LLM at ingest) ────────────────
# Model chosen by a 5-round, 16-model bake-off across 6 lineages and both
# runtimes, scored on ground-truth fact recall — see
# reports/runtime/HARDENING_V2_P4_MEASUREMENTS.md and the git history. Still off
# by default: text_gate already achieves diagram recall@1 = 1.000, so S0 buys
# query latency, not recall.
TRANSCRIBE_FIGURES = os.environ.get("RAG_TRANSCRIBE_FIGURES", "0") not in ("0", "false", "")
# SUBSTRATE_MIGRATION_V1 P3. contextualize (P3.4/O6) defaults OFF and MUST stay
# off for any KB a security-module path can read — heading text carries technique
# names and scenario family, and the Bully's grading wall requires lineage never
# reach the cousin engine. `scripts/validation/rag_runtime.py` enforces it.
CONTEXTUALIZE = os.environ.get("RAG_CONTEXTUALIZE", "0") not in ("0", "false", "")
FTS_INDEX = os.environ.get("RAG_FTS", "0") not in ("0", "false", "")
TRANSCRIBE_MODEL = os.environ.get("RAG_TRANSCRIBE_MODEL", "qwen3-vl:4b-instruct-q4_K_M")
RAG_OLLAMA_URL = os.environ.get("RAG_OLLAMA_URL", "http://portal-pipeline:9099/ollama").rstrip("/")
PIPELINE_API_KEY = os.environ.get("PIPELINE_API_KEY", "")
# Conversational kb_search (IMPROVEMENT_20261205 A1): a follow-up question is rewritten into
# a standalone query against the request's prior user turns (metadata portal5/history). The
# rewrite seat mirrors the pipeline's router classifier (LLM_ROUTER_MODEL in
# router/routing.py — this MCP module cannot import it, so the default is repeated here).
REWRITE_MODEL = os.environ.get(
    "RAG_REWRITE_MODEL", "hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M-ctx2k"
)
_REWRITE_PROMPT = (
    "Rewrite the user's question as a standalone search query, resolving pronouns and "
    "references using the conversation. Keep it short — a search query, not a sentence. "
    "If the question is already standalone, return it unchanged. Output only the query."
)
_TRANSCRIBE_PROMPT = (
    "This is a page from an engineering / compliance document. Transcribe every "
    "piece of information visible in any figure, diagram, table, or screenshot on "
    "the page: equipment tags, instrument numbers, IP addresses, setpoints, valve "
    "states, alarm labels, legend entries, and how components connect. Write it as "
    "plain prose and lists — reproduce the exact identifiers and values. If the "
    "page is only body text, reply with the single word NONE."
)


async def _standalone_query(query: str, turns: tuple[str, ...]) -> str:
    """A1: the query rewritten against the request's prior user turns, or the query itself
    when the rewrite fails length sanity (3 chars to 4x the question) or is unreachable —
    a broken rewrite must never replace the user's words."""
    history = "\n".join(f"user: {turn}" for turn in turns[-eval_scope.MAX_CONVERSATION_TURNS :])
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(
                f"{RAG_OLLAMA_URL}/api/generate",
                headers={"Authorization": f"Bearer {PIPELINE_API_KEY}"},
                json={
                    "model": REWRITE_MODEL,
                    "prompt": (
                        f"{_REWRITE_PROMPT}\n\nConversation:\n{history}\n\n"
                        f"Question: {query}\n\nStandalone query:"
                    ),
                    "stream": False,
                    "options": {"temperature": 0, "num_predict": 100},
                },
            )
            r.raise_for_status()
            rewritten = (r.json().get("response") or "").strip().strip('"')
    except httpx.HTTPError:
        return query
    if not 3 <= len(rewritten) <= len(query) * 4 or "\n" in rewritten:
        return query
    if rewritten != query:
        logger.info(
            "kb_search rewrite applied: query_len=%d rewritten_len=%d", len(query), len(rewritten)
        )
        log_user_content(logger, "kb_search rewrite", query=query, rewritten=rewritten)
    return rewritten


async def _transcribe_page(img_path: str) -> str:
    """S0: vision-LLM transcript of one rendered page ("" if body-text-only)."""
    import base64 as _b64

    b64 = _b64.b64encode(Path(img_path).read_bytes()).decode()
    try:
        async with httpx.AsyncClient(timeout=180) as c:
            r = await c.post(
                f"{RAG_OLLAMA_URL}/api/generate",
                headers={"Authorization": f"Bearer {PIPELINE_API_KEY}"},
                json={
                    "model": TRANSCRIBE_MODEL,
                    "prompt": _TRANSCRIBE_PROMPT,
                    "images": [b64],
                    "stream": False,
                    # temperature 0.0 (greedy) is a known repetition-loop
                    # trigger on VL models — measured: it drove granite-vision
                    # to 147s/page and deepseek-ocr to 33k-char dumps, both of
                    # which recovered under repeat_penalty. num_predict bounds
                    # the worst case so one bad page cannot stall an ingest.
                    "options": {
                        "temperature": 0.1,
                        "repeat_penalty": 1.1,
                        "num_predict": 1200,
                    },
                },
            )
            r.raise_for_status()
            out = (r.json().get("response") or "").strip()
    except httpx.HTTPError:
        return ""
    return "" if out.upper().startswith("NONE") or len(out) < 20 else out


# ── The composition ───────────────────────────────────────────────────────────
# The stage set is stamped into each KB at ingest (P6): a stale index against a
# changed chunker / figure policy / fusion mode is caught by the same machinery
# that catches an embedding-model swap.
def _stage_set() -> dict[str, Any]:
    # Only stages that BUILD the index belong here — a mismatch means the stored
    # vectors/tables no longer match the running config and the KB must be
    # re-ingested. `fusion_mode` was dropped (SUBSTRATE_MIGRATION_V1 P3): fusion
    # runs at search time over the same index, so an operator can A/B fusion
    # modes (or the τ re-decision can compare `text_gate` vs `unified`) on one
    # ingested KB without a re-ingest.
    return {
        "chunk_strategy": _chunking.CHUNK_STRATEGY,
        "chunk_size": _chunking.CHUNK_SIZE,
        "chunk_overlap": _chunking.CHUNK_OVERLAP,
        "figure_page_max_text": _pages.FIGURE_PAGE_MAX_TEXT,
        "transcribe_figures": TRANSCRIBE_FIGURES,
        # SUBSTRATE_MIGRATION_V1 P3 — each invalidates the index it changed
        "visual_scope": _pages.VISUAL_SCOPE,
        "contextualize": CONTEXTUALIZE,
        "fts": FTS_INDEX,
    }


def _composition() -> _pipeline.Composition:
    """This module's wiring of the stage library — built per call so a test that
    patches a stage function (``embedding.vl_embed``, ``store.text_table``, …) or
    a stage constant is honoured. Attribute access, not a bound snapshot, is what
    makes that work."""
    return _pipeline.Composition(
        name="rag_multimodal",
        get_db=_store.get_db,
        text_table=_store.text_table,
        visual_table=_store.visual_table,
        tname=_store.tname,
        vname=_store.vname,
        list_kbs=_store.list_kbs,
        read_stamp=_store.read_stamp,
        write_stamp=_store.write_stamp,
        assert_embedding_space=_store.assert_embedding_space,
        vl_model_id=_embedding.vl_model_id,
        vl_embed=_embedding.vl_embed,
        vl_embed_batch=_embedding.vl_embed_batch,
        vl_rerank=_embedding.vl_rerank,
        unavailable_error=_embedding.VLUnavailableError,
        chunk=_chunking.chunk,
        read_text=_extraction.read_text,
        read_document=(
            _extraction.read_document if _chunking.CHUNK_STRATEGY == "docling" else None
        ),
        render_pages=_pages.render_pages,
        figure_pages=_pages.figure_pages,
        transcribe_page=_transcribe_page,
        pages_dir=_PAGES_DIR,
        fusion_mode=_fusion.FUSION,
        transcribe_figures=TRANSCRIBE_FIGURES,
        visual_scope=_pages.VISUAL_SCOPE,
        contextualize=CONTEXTUALIZE,
        fts=FTS_INDEX,
        stage_set=_stage_set(),
    )


# ── Routes (contract-preserving, multimodal-backed) ───────────────────────────
_EVAL_DOC = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


def _scoped_composition() -> _pipeline.Composition:
    """Under a WFE evaluation scope the run's KB is the only KB that exists."""
    comp = _composition()
    scope = eval_scope.EVAL_SCOPE.get()
    if not scope:
        return comp
    full = comp.list_kbs
    return dataclasses.replace(comp, list_kbs=lambda: [k for k in full() if k == scope["run"]])


def _eval_sources(scope: dict[str, Any]) -> Path:
    base = os.environ.get("PORTAL5_KB_SOURCES_DIR") or os.path.join(_store.LANCE_DIR, "kb_sources")
    return eval_scope.run_root(base, scope)


async def _eval_seed_kb(request: _JsonRequest) -> JSONResponse:
    """Harness-only: write inline documents under the run's own source dir and ingest them as
    the run's KB (KB sources live in a container volume the harness cannot write to)."""
    scope = eval_scope.EVAL_SCOPE.get()
    if scope is None:
        return JSONResponse({"error": "an evaluation scope is required"}, status_code=400)
    docs = (await request.json()).get("docs") or {}
    if not docs or not all(
        isinstance(k, str) and _EVAL_DOC.match(k) and isinstance(v, str) for k, v in docs.items()
    ):
        return JSONResponse({"error": "docs must map plain file names to text"}, status_code=400)
    src = _eval_sources(scope)
    for name, text in docs.items():
        (src / name).write_text(text)
    try:
        result = await _pipeline.ingest_document(_composition(), scope["run"], src, True)
    except _VLUnavailableError as e:
        return JSONResponse({"error": str(e)}, status_code=503)
    # A doc ingestion skips (e.g. a name without a supported extension) must fail the seed:
    # it returned 200 with files_ingested 0, so every KB task ran on an empty KB (10-31).
    ingested = int(result.get("files_ingested") or 0) if isinstance(result, dict) else 0
    if ingested < len(docs):
        return JSONResponse(
            {
                **(result if isinstance(result, dict) else {}),
                "error": f"seeded {ingested} of {len(docs)} doc(s); "
                "a doc name needs a supported extension such as .md",
            },
            status_code=422,
        )
    return JSONResponse(result)


async def _eval_drop_kb(request: _JsonRequest) -> JSONResponse:
    """Harness-only: drop the run's KB tables, its stamp and its source dir. Scope required."""
    scope = eval_scope.EVAL_SCOPE.get()
    if scope is None:
        return JSONResponse({"error": "an evaluation scope is required"}, status_code=400)
    run, db, gone = scope["run"], _store.get_db(), []
    for name in (_store.tname(run), _store.vname(run)):
        if name in _store.table_names(db):
            db.drop_table(name)
            gone.append(name)
    meta = Path(_store.meta_path(run))
    if meta.exists():
        meta.unlink()
        gone.append(meta.name)
    shutil.rmtree(_eval_sources(scope), ignore_errors=True)
    return JSONResponse({"dropped": gone, "kb_id": run})


def _ingest_roots() -> list[Path]:
    """Where kb_ingest may read: PORTAL5_KB_INGEST_ROOTS (os.pathsep-separated), else the
    knowledge-base sources directory."""
    raw = os.environ.get("PORTAL5_KB_INGEST_ROOTS", "")
    roots = [Path(p).expanduser().resolve() for p in raw.split(os.pathsep) if p]
    default = os.environ.get("PORTAL5_KB_SOURCES_DIR") or os.path.join(
        _store.LANCE_DIR, "kb_sources"
    )
    return roots or [Path(default).expanduser().resolve()]


async def _ingest_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """kb_ingest: ingest a source directory. Text chunks (VL-embedded) + rendered
    PDF pages (VL-embedded) in one pass. Contract-preserved:
    args {kb_id, source_dir, rebuild, fts}, response
    {kb_id, files_ingested, chunks_added, pages_added, fts_index}."""
    if eval_scope.EVAL_SCOPE.get():
        return {"error": "kb_ingest is not available under an evaluation scope"}, 403
    kb_id = args.get("kb_id", "")
    source_dir = args.get("source_dir", "")
    rebuild = args.get("rebuild", False)
    if not kb_id or not source_dir:
        return {"error": "kb_id and source_dir are required"}, 400
    src = Path(source_dir).expanduser().resolve()
    roots = _ingest_roots()
    if not any(src == r or r in src.parents for r in roots):
        # N-28: ingest-then-search would otherwise read any path the container can.
        return (
            {
                "error": f"source_dir is outside the ingest roots {[str(r) for r in roots]} "
                "(set PORTAL5_KB_INGEST_ROOTS to allow more)"
            },
            403,
        )
    if not src.is_dir():
        return {"error": f"directory not found: {src}"}, 404
    try:
        result = await _pipeline.ingest_document(_composition(), kb_id, src, rebuild)
        return result, 200
    except _VLUnavailableError as e:
        return {"error": str(e)}, 503
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}, 500


async def _ingest(request: _JsonRequest) -> JSONResponse:
    payload, status = await _ingest_impl((await request.json()).get("arguments", {}))
    return JSONResponse(payload, status_code=status)


async def _search_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """kb_search: default multimodal — RRF fusion of text-chunk and page-image
    retrieval. Request {kb_id, query, top_k}, response {kb_id, query,
    num_results, results:[...]}.

    Each result row (SUBSTRATE_MIGRATION_V1 P2):
      text rows   — chunk_id, source_file, chunk_index, text, kind="text",
                    content_available=True, char_start, char_end, page
                    (page is null until the docling chunker lands — absent,
                    never fabricated), fused_score, reranker_prob=null.
      visual rows — chunk_id, source_file, chunk_index, page, kind="visual",
                    text=null, content_available=False, locator={source_file,
                    page}, pointer_note, fused_score, reranker_prob (the VL
                    reranker probability). A visual row is a pointer the model
                    cannot read; the router's context injector skips it.

    `fused_score` is the RRF value plus, on visual rows, the VL reranker's
    calibrated probability when the text arm has no confident answer (see
    VL_TEXT_GATE / the B1 fusion fix)."""
    scope = eval_scope.EVAL_SCOPE.get()
    kb_id = scope["run"] if scope else args.get("kb_id", "")  # the scope owns the KB
    query = args.get("query", "")
    top_k = min(int(args.get("top_k", 5)), 20)
    if not kb_id or not query:
        return {"error": "kb_id and query required"}, 400
    # A follow-up question searches rewritten against the request's prior user turns
    # (metadata portal5/history); callers without history — REST, eval harnesses — are
    # unchanged single-shot searches.
    turns = eval_scope.CONVERSATION_TURNS.get()
    if turns:
        query = await _standalone_query(query, turns)
    log_user_content(
        logger,
        "kb_search",
        kb_id=kb_id,
        query=query,
        query_type=args.get("query_type", "vector"),
        top_k=top_k,
    )
    try:
        result = await _pipeline.search(_scoped_composition(), kb_id, query, top_k)
        return result, 200
    except _pipeline.UnknownKBError as e:
        known = ", ".join(_scoped_composition().list_kbs()) or "none"
        return (
            {
                "error": f"{e} — available knowledge bases: {known} "
                "(kb_list shows them; retry kb_search with the exact kb_id)"
            },
            404,
        )
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}, 503


async def _search(request: _JsonRequest) -> JSONResponse:
    payload, status = await _search_impl((await request.json()).get("arguments", {}))
    return JSONResponse(payload, status_code=status)


async def _search_all_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """kb_search_all: multimodal search across all KBs. Contract-preserved:
    {query, top_k}, response {query, num_results, results:[{kb_id, source_file,
    text, fused_score, kind}]}."""
    query = args.get("query", "")
    top_k = min(int(args.get("top_k", 5)), 30)
    if not query:
        return {"error": "query required"}, 400
    log_user_content(
        logger,
        "kb_search_all",
        query=query,
        query_type=args.get("query_type", "vector"),
        top_k=top_k,
    )
    try:
        result = await _pipeline.search_all(_scoped_composition(), query, top_k)
        return result, 200
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}, 503


async def _search_all(request: _JsonRequest) -> JSONResponse:
    payload, status = await _search_all_impl((await request.json()).get("arguments", {}))
    return JSONResponse(payload, status_code=status)


async def reindex_all() -> dict[str, Any]:
    """In-task migration: re-embed every existing KB's text with the VL model
    (the old tables are 1024-d; VL is VL_DIM, so tables are recreated)."""
    return await _pipeline.reindex(_composition())


def register_retrieval_routes(mcp: Any) -> None:
    """Own the kb_* retrieval routes with the multimodal implementation."""
    mcp.custom_route("/tools/kb_ingest", methods=["POST"])(eval_scope.bind_route(_ingest))
    mcp.custom_route("/tools/kb_search", methods=["POST"])(eval_scope.bind_route(_search))
    mcp.custom_route("/tools/kb_search_all", methods=["POST"])(eval_scope.bind_route(_search_all))
    mcp.custom_route("/eval/seed_kb", methods=["POST"])(eval_scope.bind_route(_eval_seed_kb))
    mcp.custom_route("/eval/drop_kb", methods=["POST"])(eval_scope.bind_route(_eval_drop_kb))
