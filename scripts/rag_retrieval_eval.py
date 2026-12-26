"""RAG multimodal retrieval evaluation harness
(TASK_VL_RETRIEVAL_HARDENING_AND_CLOSEOUT_V2 P4/P5/P6).

Drives `portal.modules.research.tools.rag_multimodal` in-process against a
labelled corpus + query set, isolated to a scratch LanceDB dir and the live VL
retrieval server (:8942). Reports recall@1, recall@5 and MRR per query
category, and — for P5 — lets a fusion strategy be swapped so diagram-only and
prose-only recall can be compared for every option on the same corpus.

Usage:
  python scripts/rag_retrieval_eval.py CORPUS_DIR QUERIES.yaml [--fusion STRAT]
      [--lance-dir DIR] [--kb-id ID] [--reuse] [--out results.json]

  --fusion  rrf (default, current behaviour) | rerank_tiebreak | score_aware
  --reuse   skip ingest if the KB already exists in --lance-dir

The corpus dir holds PDFs (any nesting); QUERIES.yaml is the P4 query set.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any

import yaml

from portal.platform.retrieval import embedding as _embedding
from portal.platform.retrieval import fusion as _fusion
from portal.platform.retrieval import store as _store


def _patch_fusion(rm: Any, strategy: str) -> None:  # noqa: C901, PLR0915
    """Replace rag_multimodal._search's fusion with a strategy under test (P5).

    rrf              — unchanged: sum of 1/(k+rank), text arm inserted first so a
                       0-0 tie is decided by insertion order (== text always).
    rerank_tiebreak  — RRF, but ties broken on the visual arm's calibrated
                       reranker_prob (text rows sort after any visual row at the
                       same fused score).
    score_aware      — the visual arm contributes reranker_prob directly instead
                       of its rank position; text arm keeps 1/(k+rank).
    embed_sim        — NO VLM reranker call at all. The visual arm is ordered by
                       the Qwen3-VL *embedding* cosine similarity (from the
                       lancedb `_distance`, already computed) and that similarity
                       is blended in like score_aware. Tests whether the
                       expensive reranker earns its keep over embedding-sim.
    """
    if strategy == "rrf":
        return

    from starlette.responses import JSONResponse

    rrf_k = _fusion.RRF_K

    async def _arms(kb_id: str, query: str, top_k: int) -> Any:
        """(rrf, prob, payload) — the per-key RRF weight, the visual reranker
        probability, and the display row, collected the same way the real
        `_search` does before it fuses."""
        ttbl, vtbl = _store.text_table(kb_id), _store.visual_table(kb_id)
        if ttbl is None and vtbl is None:
            return None
        _store.assert_embedding_space(kb_id, (await _embedding.vl_model_id())[0])
        qvec = await _embedding.vl_embed(text=query, is_query=True)
        rrf: dict[tuple[str, Any], float] = {}
        prob: dict[tuple[str, Any], float] = {}
        payload: dict[tuple[str, Any], dict[str, Any]] = {}
        top_text_sim = 0.0
        if ttbl is not None:
            trows = ttbl.search(qvec).limit(top_k * 3).to_list()
            if trows:
                top_text_sim = max(0.0, 1.0 - trows[0].get("_distance", 2.0) / 2.0)
            for rank, r in enumerate(trows):
                key = ("text", r["chunk_id"])
                rrf[key] = rrf.get(key, 0.0) + 1.0 / (rrf_k + rank)
                payload[key] = {
                    **{k: r[k] for k in ("source_file", "chunk_index", "text")},
                    "kind": "text",
                    "reranker_prob": None,
                }
        if vtbl is not None:
            coarse = vtbl.search(qvec).limit(top_k * 3).to_list()
            if strategy == "embed_sim":
                # no reranker: order by embedding cosine sim (1 - L2^2/2 for unit
                # vectors == cosine); blend that sim in as the "prob"
                ordered = sorted(coarse, key=lambda r: r.get("_distance", 9e9))
                order = [
                    {"index": i, "score": max(0.0, 1.0 - r.get("_distance", 2.0) / 2.0)}
                    for i, r in enumerate(ordered)
                ][: min(len(coarse), top_k * 2)]
                coarse = ordered
            else:
                cands = [{"image_path": r["image_path"]} for r in coarse]
                order = (
                    await _embedding.vl_rerank(query, cands, min(len(cands), top_k * 2))
                    if cands
                    else []
                )
            for rank, o in enumerate(order):
                r = coarse[o["index"]]
                key = ("visual", r["chunk_id"])
                rrf[key] = rrf.get(key, 0.0) + 1.0 / (rrf_k + rank)
                prob[key] = float(o["score"])
                payload[key] = {
                    "source_file": r["source_file"],
                    "chunk_index": r["page"],
                    "page": r["page"],
                    "text": f"[page image {r['source_file']} p{r['page']}]",
                    "kind": "visual",
                    "reranker_prob": round(float(o["score"]), 5),
                }
        return rrf, prob, payload, top_text_sim

    gate = float(os.environ.get("VL_FUSION_GATE", "0.0"))
    text_gate = float(os.environ.get("VL_TEXT_GATE", "0.72"))

    def _fuse(
        rrf: dict[Any, Any],
        prob: dict[Any, Any],
        top_k: int,
        top_text_sim: float,
        text_gate: float = text_gate,
    ) -> list[Any]:
        if strategy == "rerank_tiebreak":
            # visual wins a tie only if its prob clears the gate (0.0 == always)
            return sorted(
                rrf.items(),
                key=lambda kv: (
                    -kv[1],
                    -(prob.get(kv[0], -1.0) if prob.get(kv[0], 0.0) >= gate else -1.0),
                ),
            )[:top_k]
        if strategy == "text_gate":
            # only let the visual arm's signal override text when the TEXT arm
            # has no confident answer (top_text_sim < text_gate). Prose queries
            # (top_text_sim ~0.75+) keep text first; diagram queries
            # (top_text_sim ~0.5) let the visual page win. The separating signal
            # is measured (prob_dump.out), not fitted to the acceptance set.
            w = 1.0 if top_text_sim < text_gate else 0.0
            blended = {k: v + (w * prob[k] if k in prob else 0.0) for k, v in rrf.items()}
            return sorted(blended.items(), key=lambda kv: -kv[1])[:top_k]
        if strategy in ("score_aware", "embed_sim"):
            # blend the visual signal (reranker prob, or embedding sim) into the
            # visual contribution — but only the part above the gate
            blended = {
                k: v + (max(0.0, prob[k] - gate) if k in prob else 0.0) for k, v in rrf.items()
            }
            return sorted(blended.items(), key=lambda kv: -kv[1])[:top_k]
        raise ValueError(strategy)

    # The arms (both retrievals + reranker scores) do not depend on tau, so a tau sweep
    # computes them once per query and only re-fuses.
    arms_cache: dict[tuple[str, str, int], Any] = rm.__dict__.setdefault("_eval_arms_cache", {})

    async def _search(request: Any) -> Any:
        args = (await request.json()).get("arguments", {})
        kb_id, query = args.get("kb_id", ""), args.get("query", "")
        top_k = min(int(args.get("top_k", 5)), 20)
        tg = float(args.get("text_gate", text_gate))
        try:
            key = (kb_id, query, top_k)
            if key not in arms_cache:
                arms_cache[key] = await _arms(kb_id, query, top_k)
            arms = arms_cache[key]
            if arms is None:
                return JSONResponse({"error": f"unknown kb_id '{kb_id}'"}, status_code=404)
            rrf, prob, payload, top_text_sim = arms
            fused = _fuse(rrf, prob, top_k, top_text_sim, tg)
            results = [{**payload[k], "fused_score": round(s, 5)} for k, s in fused]
            return JSONResponse(
                {"kb_id": kb_id, "query": query, "num_results": len(results), "results": results}
            )
        except Exception as e:  # noqa: BLE001
            return JSONResponse({"error": str(e)}, status_code=503)

    rm._search = _search


class _Req:
    def __init__(self, args: dict[str, Any]) -> None:
        self._a = {"arguments": args}

    async def json(self) -> dict[str, Any]:
        return self._a


async def _ingest(rm: Any, kb_id: str, corpus: Path) -> dict[str, Any]:
    r = await rm._ingest(_Req({"kb_id": kb_id, "source_dir": str(corpus), "rebuild": True}))
    return dict(json.loads(r.body))


async def _search(
    rm: Any, kb_id: str, query: str, top_k: int = 10, text_gate: float | None = None
) -> list[dict[str, Any]]:
    args: dict[str, Any] = {"kb_id": kb_id, "query": query, "top_k": top_k}
    if text_gate is not None:
        args["text_gate"] = text_gate
    r = await rm._search(_Req(args))
    body = json.loads(r.body)
    if "results" not in body:
        raise RuntimeError(body.get("error", body))
    return list(body["results"])


def _rank_of(
    results: list[dict[str, Any]], targets: list[str], target_page: int | None, category: str
) -> int | None:
    """1-indexed rank of the first result matching any accepted target. For
    diagram_only with a target_page, a text hit on the right file does NOT
    count — the figure page must come back.

    `targets` is `target_file` plus any `also_accept` entries. `also_accept` is
    ONLY for a query a second document genuinely answers (a NERC standard and
    the operator procedure that implements it both state the same requirement) —
    never to launder a wrong retrieval into a hit. Each use is justified inline
    in queries.yaml."""
    for i, r in enumerate(results, 1):
        if Path(r.get("source_file", "")).name not in targets:
            continue
        if category == "diagram_only" and target_page is not None:
            if r.get("kind") == "visual" and r.get("page") == target_page:
                return i
            continue
        return i
    return None


async def _run_query(
    rm: Any, kb_id: str, q: dict[str, Any], top_k: int, text_gate: float | None = None
) -> dict[str, Any]:
    t0 = time.time()
    for attempt in range(4):  # tolerate a VL-server restart mid-run
        try:
            results = await _search(rm, kb_id, q["query"], top_k=top_k, text_gate=text_gate)
            break
        except RuntimeError as e:
            if attempt == 3 or "unavailable" not in str(e):
                raise
            await asyncio.sleep(10)
    targets = [q["target_file"], *q.get("also_accept", [])]
    rank = _rank_of(results, targets, q.get("target_page"), q["category"])
    row = {
        "id": q["id"],
        "category": q["category"],
        "rank": rank,
        "hit@1": bool(rank == 1),
        "hit@5": bool(rank and rank <= 5),
        "rr": round(1.0 / rank if rank else 0.0, 3),
        "latency_s": round(time.time() - t0, 2),
        "top": [
            (r.get("kind"), Path(r.get("source_file", "")).name, r.get("page")) for r in results[:3]
        ],
    }
    print(json.dumps(row))
    return row


def _arms_cache(rm: Any, path: str, *, save: bool) -> None:
    """Load (before the run) or write (after it) the tau-independent arms, if a path is given."""
    import pickle

    if not path:
        return
    if save:
        Path(path).write_bytes(pickle.dumps(rm.__dict__.get("_eval_arms_cache", {})))
    elif Path(path).is_file():
        rm._eval_arms_cache = pickle.loads(Path(path).read_bytes())  # noqa: S301 - own file


async def _tau_sweep(
    rm: Any, kb_id: str, qset: list[dict[str, Any]], top_k: int, taus: list[float]
) -> list[dict[str, Any]]:
    """Score every tau on the same arms (cached per query by the patched _search)."""

    def _m(xs: list[dict[str, Any]], k: str) -> float:
        return round(sum(float(x[k]) for x in xs) / len(xs), 3) if xs else 0.0

    sweep: list[dict[str, Any]] = []
    for tau in taus:
        rs = [await _run_query(rm, kb_id, q, top_k, text_gate=tau) for q in qset]
        dia = [r for r in rs if r["category"] == "diagram_only"]
        pro = [r for r in rs if r["category"] == "prose_only"]
        sweep.append(
            {
                "tau": tau,
                "diagram_r1": _m(dia, "hit@1"),
                "diagram_mrr": _m(dia, "rr"),
                "prose_r1": _m(pro, "hit@1"),
                "prose_r5": _m(pro, "hit@5"),
                "prose_mrr": _m(pro, "rr"),
                "all_r1": _m(rs, "hit@1"),
            }
        )
    return sweep


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("queries")
    ap.add_argument(
        "--fusion",
        default="rrf",
        choices=["rrf", "rerank_tiebreak", "score_aware", "embed_sim", "text_gate"],
    )
    ap.add_argument("--lance-dir", default="/tmp/portal5_rag_eval_lance")
    ap.add_argument("--kb-id", default="ragEval")
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--out", default="")
    ap.add_argument(
        "--top-k", type=int, default=10, help="search depth; drives coarse limit + rerank width"
    )
    ap.add_argument("--categories", default="", help="comma-list to restrict the query set")
    ap.add_argument(
        "--tau-sweep",
        default="",
        help="text_gate only: comma-list of VL_TEXT_GATE values, scored on one set of arms",
    )
    ap.add_argument(
        "--arms-cache",
        default="",
        help="pickle of the tau-independent arms; loaded if present, written after the run",
    )
    a = ap.parse_args()

    os.environ.setdefault("VL_RETRIEVAL_URL", "http://localhost:8946/vl")
    Path(a.lance_dir).mkdir(parents=True, exist_ok=True)

    import portal.modules.research.tools.rag_multimodal as rm

    # SEAM V1: point the shared store stage at the scratch dir (it read the env
    # var at import, before argv was parsed), reset the connection cache, and set
    # this composition's rendered-page dir.
    _store.LANCE_DIR = a.lance_dir
    _store.RAG_DIR = os.path.join(a.lance_dir, "rag")
    _store._db = None
    rm._PAGES_DIR = Path(a.lance_dir) / "rag_pages"
    _arms_cache(rm, a.arms_cache, save=False)
    _patch_fusion(rm, a.fusion)

    qset = yaml.safe_load(Path(a.queries).read_text())["queries"]
    if a.categories:
        want = set(a.categories.split(","))
        qset = [q for q in qset if q["category"] in want]

    ingest_info: dict[str, Any] = {"skipped": True}
    if not a.reuse or not (Path(a.lance_dir) / "rag" / f"kb_{a.kb_id}.lance").exists():
        t0 = time.time()
        ingest_info = await _ingest(rm, a.kb_id, Path(a.corpus))
        ingest_info["_ingest_s"] = round(time.time() - t0, 1)
        print("ingest:", json.dumps(ingest_info))

    rows = [await _run_query(rm, a.kb_id, q, a.top_k) for q in qset]
    per_cat: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        per_cat.setdefault(r["category"], []).append(r)

    summary: dict[str, Any] = {}
    for cat, rs in sorted(per_cat.items()):
        n = len(rs)
        lat = sorted(r.get("latency_s", 0.0) for r in rs)
        summary[cat] = {
            "n": n,
            "recall@1": round(sum(r["hit@1"] for r in rs) / n, 3),
            "recall@5": round(sum(r["hit@5"] for r in rs) / n, 3),
            "mrr": round(sum(r["rr"] for r in rs) / n, 3),
            "latency_s_median": lat[n // 2],
            "latency_s_mean": round(sum(lat) / n, 2),
        }
    out = {
        "fusion": a.fusion,
        "corpus": str(a.corpus),
        "n_docs": ingest_info.get("files_ingested"),
        "ingest": ingest_info,
        "summary": summary,
        "rows": rows,
    }
    if a.tau_sweep and a.fusion == "text_gate":
        taus = [float(t) for t in a.tau_sweep.split(",")]
        out["tau_sweep"] = await _tau_sweep(rm, a.kb_id, qset, a.top_k, taus)
        print("\n" + json.dumps(out["tau_sweep"], indent=2))
    _arms_cache(rm, a.arms_cache, save=True)
    print("\n" + json.dumps(summary, indent=2))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=2))
        print("wrote", a.out)


if __name__ == "__main__":
    asyncio.run(main())
