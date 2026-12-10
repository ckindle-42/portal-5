"""VL retrieval-server client stage — moved verbatim from ``rag_multimodal``
(SEAM V1 P3).

Embedding + rerank + live-model identity against the retrieval surface at
``VL_RETRIEVAL_URL``: EmbeddingGemma 2's VL-compatible surface (``:8946/vl``, 768d,
TASK_EG2_CUTOVER_V1 C4), which embeds itself and forwards ``/rerank`` to the Qwen3-VL
reranker on :8942. Single-flight discipline, the ``_MODEL_ID_CACHE`` TTL, the dim guard,
and the ``VLUnavailableError`` → 503 / everything-else → 500 error mapping are
all preserved. ``rag_multimodal`` keeps thin aliases for the transition.
"""

from __future__ import annotations

import base64
import contextlib
import logging
import os
import time
from pathlib import Path
from typing import Any, cast

import httpx

logger = logging.getLogger(__name__)

VL_URL = os.environ.get("VL_RETRIEVAL_URL", "http://localhost:8946/vl")
VL_DIM = int(os.environ.get("VL_EMBEDDING_DIM", "768"))
VL_EMBED_MAX_ITEMS = max(1, int(os.environ.get("VL_EMBED_MAX_ITEMS", "24")))

_MODEL_ID_CACHE: dict[str, Any] = {"value": None, "at": 0.0}
_MODEL_ID_TTL = float(os.environ.get("VL_MODEL_ID_TTL", "300"))

# The embedder only opens an `*_path` under its own `_MEDIA_ROOTS`; a consumer in another
# filesystem namespace (the Docker MCPs' named volume) has no path it can share and must
# send `*_b64` instead. Learned once per process from the server's 400, so the fix holds
# for every consumer without an env flag anyone can forget.
_MEDIA_B64 = False


def _inline_images(items: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Items with their page images as `image_b64`; None if a path is unreadable here too."""
    out: list[dict[str, Any]] = []
    for it in items:
        path = it.get("image_path")
        if path and not it.get("image_b64"):
            try:
                data = Path(str(path)).read_bytes()
            except OSError:
                return None
            it = {**it, "image_b64": base64.b64encode(data).decode()}
            del it["image_path"]
        out.append(it)
    return out or None


def _path_rejected(detail: str) -> bool:
    """The servers' path-visibility refusals: outside the media roots, absent for them,
    or the reranker's upstream 400 for a file it could not open."""
    return (
        "not under an allowed media root" in detail
        or " not found: " in detail
        or "image not found" in detail
        or "400 Bad Request" in detail
    )


class VLUnavailableError(Exception):
    """The retrieval surface is not serving a working model (see ``VL_RETRIEVAL_URL``/ready)."""


def vl_error(exc: Exception) -> VLUnavailableError:
    detail = str(exc)
    if isinstance(exc, httpx.HTTPStatusError):
        with contextlib.suppress(Exception):
            detail = exc.response.json().get("error", exc.response.text)
    return VLUnavailableError(f"VL retrieval server unavailable: {detail} (check {VL_URL}/ready)")


async def vl_model_id() -> tuple[str, int]:
    """(embed_model, dim) the live VL server is serving. `vl_embed_batch`
    already guards dim; this catches a same-dim different-model swap (the `-6bit`
    flavour, a re-conversion, a changed VL_EMBED_MODEL default) that stored
    vectors and live queries would otherwise silently occupy different spaces.

    Cached for VL_MODEL_ID_TTL seconds: the model cannot change within a run
    without a server restart, and `/health` shares the server's single-threaded
    event loop with `model.process()` — probing it on every kb_search would
    stall behind an in-flight embed/rerank. `timeout` is generous for the same
    reason."""
    now = time.time()
    if _MODEL_ID_CACHE["value"] and now - _MODEL_ID_CACHE["at"] < _MODEL_ID_TTL:
        return cast(tuple[str, int], _MODEL_ID_CACHE["value"])
    try:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.get(f"{VL_URL}/health")
            r.raise_for_status()
            j = r.json()
        val = (str(j.get("embed_model", "?")), int(j.get("embedding_dim", VL_DIM)))
    except (httpx.HTTPError, ValueError) as e:
        raise vl_error(e) from e
    _MODEL_ID_CACHE.update(value=val, at=now)
    return val


async def vl_embed_batch(items: list[dict[str, Any]]) -> list[list[float]]:
    """items: list of {text?, image_path?, is_query?}. Instruction is applied
    server-side for is_query items only; chunk/page items carry none."""
    global _MEDIA_B64
    if not items:
        return []
    # Cap the POST body: a whole document's chunks (or every page image) in one
    # request is unbounded by construction. Split into <= VL_EMBED_MAX_ITEMS
    # requests, issued sequentially (the server serialises on one lock anyway),
    # and concatenate in order. The server also sub-chunks at VL_MAX_BATCH — the
    # two bounds are independent (request size vs. forward-pass memory).
    vecs: list[list[float]] = []
    try:
        async with httpx.AsyncClient(timeout=180) as c:
            for start in range(0, len(items), VL_EMBED_MAX_ITEMS):
                batch = items[start : start + VL_EMBED_MAX_ITEMS]
                if _MEDIA_B64:
                    batch = _inline_images(batch) or batch
                r = await c.post(f"{VL_URL}/embed_batch", json={"items": batch})
                if r.status_code == 400 and _path_rejected(r.text) and not _MEDIA_B64:
                    inline = _inline_images(batch)
                    if inline is not None:
                        _MEDIA_B64 = True
                        logger.info("VL embedder cannot read our media paths; inlining (b64)")
                        batch = inline
                        r = await c.post(f"{VL_URL}/embed_batch", json={"items": batch})
                r.raise_for_status()
                vecs.extend(r.json()["embeddings"])
    except httpx.HTTPError as e:
        raise vl_error(e) from e
    for v in vecs:
        if len(v) != VL_DIM:
            raise VLUnavailableError(f"VL embedding dim {len(v)} != VL_EMBEDDING_DIM {VL_DIM}")
    return vecs


async def vl_embed(
    text: str | None = None, image_path: str | None = None, is_query: bool = False
) -> list[float]:
    item: dict[str, Any] = {"is_query": is_query}
    if text:
        item["text"] = text
    if image_path:
        item["image_path"] = image_path
    return (await vl_embed_batch([item]))[0]


async def vl_rerank(
    query: str, candidates: list[dict[str, Any]], top_n: int
) -> list[dict[str, Any]]:
    """candidates: list of {text?, image_path?}. One call; the server chunks it
    at VL_RERANK_CHUNK. Returns [{index, score}] ordered best-first."""
    global _MEDIA_B64
    body: dict[str, Any] = {"query": {"text": query}, "documents": candidates, "top_n": top_n}
    try:
        async with httpx.AsyncClient(timeout=300) as c:
            if _MEDIA_B64:
                body["documents"] = _inline_images(candidates) or candidates
            r = await c.post(f"{VL_URL}/rerank", json=body)
            if r.status_code in (400, 502) and _path_rejected(r.text) and not _MEDIA_B64:
                inline = _inline_images(candidates)
                if inline is not None:
                    _MEDIA_B64 = True
                    logger.info("VL reranker cannot read our media paths; inlining (b64)")
                    body["documents"] = inline
                    r = await c.post(f"{VL_URL}/rerank", json=body)
            r.raise_for_status()
            return cast(list[dict[str, Any]], r.json()["results"])
    except httpx.HTTPError as e:
        raise vl_error(e) from e
