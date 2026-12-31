"""Portal 5 RAG MCP Server.

Multiple knowledge bases (KBs) backed by LanceDB. Retrieval is multimodal
(TASK_RAG_VISUAL_OVERHAUL_V1): kb_ingest renders PDF pages to images and
embeds them alongside text chunks with the Qwen3-VL retrieval server, and
kb_search fuses text + page-image retrieval (RRF) by default. Those routes
live in rag_multimodal; this server keeps the KB-lifecycle tools
(kb_list / kb_optimize / kb_versions / kb_restore) and registers the
multimodal retrieval routes.

Port: 8921 (RAG_MCP_PORT env override).
"""

import asyncio
import contextlib
import logging
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.modules.research.tools import rag_multimodal
from portal.modules.research.tools.rag_multimodal import register_retrieval_routes
from portal.platform.data_loader import load_data
from portal.platform.mcp_host import eval_scope
from portal.platform.mcp_host.build_info import build_info
from portal.platform.mcp_host.eval_scope import bind_native_context
from portal.platform.mcp_host.logging_config import log_user_content
from portal.platform.mcp_host.tool_support import align_native_tools
from portal.platform.retrieval import embedding as _embedding
from portal.platform.retrieval import store as _store

logger = logging.getLogger(__name__)
mcp = MCPServer("rag")

LANCE_DIR = os.environ.get("PORTAL5_LANCE_DIR", "/Volumes/data01/portal5_lance")
RAG_DIR = os.path.join(LANCE_DIR, "rag")
# Retrieval (embedding + rerank) is now the Qwen3-VL retrieval server — see
# rag_multimodal. kb_ingest/kb_search/kb_search_all are owned there. The
# lifecycle tools below (kb_optimize/versions/restore/list) stay here.
EMBEDDING_DIM = int(os.environ.get("VL_EMBEDDING_DIM", "768"))
CHUNK_SIZE = int(os.environ.get("RAG_CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.environ.get("RAG_CHUNK_OVERLAP", "150"))

_db: Any = None
_kb_cache: dict[str, Any] = {}


def _get_db() -> Any:
    """The one KB store (retrieval.store), shared with kb_ingest / kb_search."""
    return _store.get_db()


def _kb_table(kb_id: str) -> Any:
    """A KB's text table through retrieval.store, or None. This module used to keep its own
    naming (lower-cased, sanitised) and an unpaged table listing: kb_list then dropped any KB
    whose id was not lower-case alphanumeric, listed `_visual` tables as KBs, and could skip
    tables past the first page (N-29)."""
    return _store.text_table(kb_id)


def _list_kbs() -> list[str]:
    """All KBs, through retrieval.store's paged listing (visual tables excluded)."""
    return _store.list_kbs()


_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route


@_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    try:
        kbs = _list_kbs()
        return JSONResponse(
            {"status": "ok", "service": "rag-mcp", "knowledge_bases": kbs, **build_info()}
        )
    except Exception as e:
        return JSONResponse({"status": "degraded", "error": str(e), **build_info()})


TOOLS_MANIFEST = load_data("config/inference", "tools_manifest_rag_mcp")


@_route("/tools", methods=["GET"])
async def list_tools(request: Request) -> JSONResponse:
    return JSONResponse(TOOLS_MANIFEST)


_DOCLING_FORMATS = (".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm", ".epub")
_docling_converter: Any = None


def _get_docling_converter() -> Any:
    """Lazily build and cache a Docling DocumentConverter (expensive to init)."""
    global _docling_converter
    if _docling_converter is None:
        from docling.document_converter import DocumentConverter

        _docling_converter = DocumentConverter()
    return _docling_converter


def _docling_convert(path: Path) -> str:
    """Blocking Docling conversion -> markdown. Raises on any failure.

    Kept as a module-level indirection so unit tests can patch it without
    installing docling on the host (docling ships only in Dockerfile.mcp).
    """
    result = _get_docling_converter().convert(str(path))
    return str(result.document.export_to_markdown())


def _docling_document(path: Path) -> Any:
    """Blocking Docling conversion -> the ``DoclingDocument`` itself (not the
    markdown string). SUBSTRATE_MIGRATION_V1 P3.2: the retrieval chunker needs
    ``prov.page_no`` and heading structure, both discarded by
    ``export_to_markdown``. Module-level so tests can patch it."""
    return _get_docling_converter().convert(str(path)).document


async def _read_file(path: Path) -> str:
    """Extract text via Docling (preferred) with pypdf/python-docx fallback.

    Docling adds table extraction, layout preservation, and reading-order
    awareness, and extends coverage to PPTX/XLSX/HTML/EPUB. Conversion runs
    in a worker thread (CPU-bound). Falls back to pypdf (PDF) or python-docx
    (DOCX) when docling is unavailable, fails, or returns no usable text.
    """
    suffix = path.suffix.lower()
    if suffix in (".md", ".txt"):
        return path.read_text(encoding="utf-8", errors="replace")

    if suffix in _DOCLING_FORMATS:
        try:
            text = await asyncio.to_thread(_docling_convert, path)
            if text and len(text.strip()) > 20:
                return text
            logger.warning("Docling returned no usable text (ext=%s), falling back", suffix)
            log_user_content(logger, "Docling empty text", path=str(path))
        except Exception as e:
            logger.warning(
                "Docling read failed (ext=%s), falling back: %s", suffix, type(e).__name__
            )
            log_user_content(logger, "Docling read failed", path=str(path), error=str(e))

    if suffix == ".pdf":
        # pymupdf first: it is already a hard dep (research extra, used by
        # portal.platform.retrieval.pages.render_pages) so this fallback works host-native, where
        # docling and pypdf are not installed (docling ships only in
        # Dockerfile.mcp). pypdf stays as a second try.
        try:
            import pymupdf

            with pymupdf.open(str(path)) as doc:  # type: ignore[no-untyped-call]  # pymupdf open() is untyped
                text = "\n\n".join(page.get_text() for page in doc)
            if text.strip():
                return text
        except Exception as e:
            logger.warning("pymupdf PDF read failed: %s", type(e).__name__)
            log_user_content(logger, "pymupdf PDF read failed", path=str(path), error=str(e))
        try:
            from pypdf import (  # type: ignore[import-not-found]  # Docker-only dep
                PdfReader,
            )

            r = PdfReader(str(path))
            return "\n\n".join(p.extract_text() or "" for p in r.pages)
        except Exception as e:
            logger.warning("PDF fallback read failed: %s", type(e).__name__)
            log_user_content(logger, "PDF fallback read failed", path=str(path), error=str(e))
            return ""
    if suffix == ".docx":
        try:
            from docx import Document

            d = Document(str(path))
            return "\n\n".join(p.text for p in d.paragraphs)
        except Exception as e:
            logger.warning("DOCX fallback read failed: %s", type(e).__name__)
            log_user_content(logger, "DOCX fallback read failed", path=str(path), error=str(e))
            return ""
    return ""


async def _scoped(request: Request) -> bool:
    """True when the request carries a WFE evaluation scope (maintenance tools refuse it)."""
    try:
        return bool((await request.json()).get("eval"))
    except Exception:  # noqa: BLE001
        return False


# ── KB-lifecycle tool impls — native tools and REST routes both call these.
# `scoped` is the caller's evaluation-scope flag: the truthiness of the REST
# body's `eval`, or a bound native context's EVAL_SCOPE. ──────────────────────
async def kb_optimize_impl(args: dict[str, Any], scoped: bool) -> tuple[dict[str, Any], int]:
    if scoped:
        return {"error": "not available under an evaluation scope"}, 403
    kb_id = args.get("kb_id", "")
    if not kb_id:
        return {"error": "kb_id required"}, 400
    table = _kb_table(kb_id)
    if table is None:
        return {"error": f"unknown kb_id '{kb_id}'"}, 404
    rows = len(table)
    if rows < 256:
        return (
            {
                "kb_id": kb_id,
                "rows": rows,
                "skipped": "fewer than 256 chunks; brute-force scan is already fast",
            },
            200,
        )
    num_partitions = min(512, int(rows**0.5))
    try:
        # num_sub_vectors must divide the embedding dim (1024); the lancedb
        # default of 96 does not and raises. 64 divides 1024 cleanly.
        table.create_index(
            metric="l2",
            num_partitions=num_partitions,
            num_sub_vectors=64,
            replace=True,
        )
    except Exception as e:
        return {"error": f"index build failed: {e}"}, 500
    with contextlib.suppress(Exception):
        table.optimize()
    return (
        {
            "kb_id": kb_id,
            "rows": rows,
            "index": "IVF_PQ",
            "num_partitions": num_partitions,
            "num_sub_vectors": 64,
        },
        200,
    )


async def kb_versions_impl(args: dict[str, Any], scoped: bool) -> tuple[dict[str, Any], int]:
    if scoped:
        return {"error": "not available under an evaluation scope"}, 403
    kb_id = args.get("kb_id", "")
    if not kb_id:
        return {"error": "kb_id required"}, 400
    table = _kb_table(kb_id)
    if table is None:
        return {"error": f"unknown kb_id '{kb_id}'"}, 404
    versions = [
        # timestamp is a datetime — not JSON serializable without str()
        {"version": v["version"], "timestamp": str(v["timestamp"])}
        for v in table.list_versions()
    ]
    tags = {}
    with contextlib.suppress(Exception):
        for name, t in table.tags.list().items():
            tags[name] = t["version"] if isinstance(t, dict) else getattr(t, "version", None)
    return (
        {"kb_id": kb_id, "current_version": table.version, "versions": versions, "tags": tags},
        200,
    )


async def kb_restore_impl(args: dict[str, Any], scoped: bool) -> tuple[dict[str, Any], int]:
    if scoped:
        return {"error": "not available under an evaluation scope"}, 403
    kb_id = args.get("kb_id", "")
    version = args.get("version")
    if not kb_id or version is None:
        return {"error": "kb_id and version required"}, 400
    table = _kb_table(kb_id)
    if table is None:
        return {"error": f"unknown kb_id '{kb_id}'"}, 404
    try:
        table.restore(int(version))
    except Exception as e:
        return {"error": f"restore failed: {e}"}, 400
    return {"kb_id": kb_id, "restored_to": int(version), "current_version": table.version}, 200


async def kb_list_impl(scope: dict[str, Any] | None) -> tuple[dict[str, Any], int]:
    # Searchability needs the live embedder's dim; bounded so a wedged embedder cannot hang this.
    try:
        live_model, live_dim = await asyncio.wait_for(_embedding.vl_model_id(), 4)
    except Exception as e:  # noqa: BLE001 — report every KB unsearchable with the reason
        live_model, live_dim = "", None
        embedder_error = str(e) or type(e).__name__
    kbs = []
    for kb_id in [k for k in _list_kbs() if not scope or k == scope["run"]]:
        t = _kb_table(kb_id)
        if t is not None:
            stamp = rag_multimodal._read_stamp(kb_id) or {}
            stored = _store.vector_dim(t)
            row = {
                "kb_id": kb_id,
                "chunks": len(t),
                "embed_model": stamp.get("embed_model"),
                "vl_dim": stamp.get("vl_dim"),
                "searchable": True,
            }
            if live_dim is None:
                row["searchable"] = False
                row["reason"] = f"the retrieval embedder is unreachable: {embedder_error}"
                row["remedy"] = "bring the VL retrieval server back (its /ready) and retry"
            elif stored is not None and stored != live_dim:
                row["searchable"] = False
                row["reason"] = (
                    f"stored vectors are {stored}-dimensional but the live embedder "
                    f"serves {live_dim}-d ({live_model})"
                )
                row["remedy"] = (
                    f"re-ingest it (kb_ingest kb_id='{kb_id}' with rebuild=true); "
                    "nothing is deleted or rebuilt automatically"
                )
            kbs.append(row)
    return {"knowledge_bases": kbs}, 200


@_route("/tools/kb_optimize", methods=["POST"])
async def kb_optimize_endpoint(request: Request) -> JSONResponse:
    scoped = await _scoped(request)
    payload, status = await kb_optimize_impl((await request.json()).get("arguments", {}), scoped)
    return JSONResponse(payload, status_code=status)


@_route("/tools/kb_versions", methods=["POST"])
async def kb_versions_endpoint(request: Request) -> JSONResponse:
    scoped = await _scoped(request)
    payload, status = await kb_versions_impl((await request.json()).get("arguments", {}), scoped)
    return JSONResponse(payload, status_code=status)


@_route("/tools/kb_restore", methods=["POST"])
async def kb_restore_endpoint(request: Request) -> JSONResponse:
    scoped = await _scoped(request)
    payload, status = await kb_restore_impl((await request.json()).get("arguments", {}), scoped)
    return JSONResponse(payload, status_code=status)


@_route("/tools/kb_list", methods=["POST"])
async def kb_list_endpoint(request: Request) -> JSONResponse:
    try:
        scope = eval_scope.parse((await request.json()).get("eval"))
    except eval_scope.ScopeError as e:
        return JSONResponse({"error": f"eval scope: {e}"}, status_code=400)
    except Exception:  # noqa: BLE001 — no body
        scope = None
    payload, status = await kb_list_impl(scope)
    return JSONResponse(payload, status_code=status)


# kb_ingest / kb_search / kb_search_all are owned by the multimodal
# implementation — one retrieval path, not two.
register_retrieval_routes(mcp)


# Native tools call the impls directly — the same functions the REST routes wrap.
# Under a bound native context the evaluation scope lives in EVAL_SCOPE, so the
# maintenance refusal flag is "a scope is set" and kb_list reads it directly.


@mcp.tool()
async def kb_ingest(
    kb_id: str, source_dir: str, rebuild: bool = False, fts: bool = False
) -> dict[str, Any]:
    payload, _ = await rag_multimodal._ingest_impl(
        {"kb_id": kb_id, "source_dir": source_dir, "rebuild": rebuild, "fts": fts}
    )
    return payload


@mcp.tool()
async def kb_search(
    kb_id: str, query: str, query_type: str = "vector", top_k: int = 5
) -> dict[str, Any]:
    payload, _ = await rag_multimodal._search_impl(
        {"kb_id": kb_id, "query": query, "query_type": query_type, "top_k": top_k}
    )
    return payload


@mcp.tool()
async def kb_search_all(query: str, query_type: str = "vector", top_k: int = 5) -> dict[str, Any]:
    payload, _ = await rag_multimodal._search_all_impl(
        {"query": query, "query_type": query_type, "top_k": top_k}
    )
    return payload


@mcp.tool()
async def kb_list() -> dict[str, Any]:
    payload, _ = await kb_list_impl(eval_scope.EVAL_SCOPE.get())
    return payload


@mcp.tool()
async def kb_optimize(kb_id: str) -> dict[str, Any]:
    payload, _ = await kb_optimize_impl({"kb_id": kb_id}, eval_scope.EVAL_SCOPE.get() is not None)
    return payload


@mcp.tool()
async def kb_versions(kb_id: str) -> dict[str, Any]:
    payload, _ = await kb_versions_impl({"kb_id": kb_id}, eval_scope.EVAL_SCOPE.get() is not None)
    return payload


@mcp.tool()
async def kb_restore(kb_id: str, version: int) -> dict[str, Any]:
    payload, _ = await kb_restore_impl(
        {"kb_id": kb_id, "version": version}, eval_scope.EVAL_SCOPE.get() is not None
    )
    return payload


def main() -> None:
    port = int(os.environ.get("RAG_MCP_PORT", "8921"))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)


bind_native_context(mcp)
align_native_tools(mcp, TOOLS_MANIFEST)

if __name__ == "__main__":
    main()
