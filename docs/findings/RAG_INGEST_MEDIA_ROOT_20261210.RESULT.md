# RESULT — RAG PDF ingest: "image path not under an allowed media root"

**Lane:** `lane/rag-media-root-20261210` · **Base:** `cae57f6e523a` · **Date:** 2026-12-10
**Brief:** `coding_task/generated/BRIEF_RAG_INGEST_MEDIA_ROOT_20261210.md`
**Code walk:** `docs/findings/RAG_INGEST_MEDIA_ROOT_20261210.FINDING.md`

**RESULT:** code complete, gates green, **unproven against the live stack** — the container
run, the MCP `kb_ingest`/`kb_search` proof and the T002 re-run are the orchestrator's
(`## Orchestrator runs` below). No test was added; behaviour is proven, or left to be
proven, live.

## What was wrong

1. **The page images were written where only the writer could see them.** `kb_ingest`
   renders PDF pages into `RAG_PAGES_DIR` (default `<PORTAL5_LANCE_DIR>/rag_pages`) and
   posts that string to the embedder as `image_path`. On the compose stack the writer is
   `mcp-rag`, whose `PORTAL5_LANCE_DIR` is `/app/data/portal5_lance` on a **named Docker
   volume**; the embedder is the host EG2 process on `:8946`. It realpaths the string
   against `/Users/chris/AI_Output`, `/Volumes/data01` and the temp dir and refuses it.
   Not a narrow root — the host cannot reach that file by any path (the file is not on the
   host filesystem at all). The same defect broke `kb_search`: the reranker (`:8942`, via
   `:8946/vl/rerank`) reads the stored page paths from the same host.
2. **The A/B harness was told not to reuse.** Both 2026-12-10 runs wrote `"reuse": false`
   into `job.json`, so the PageIndex arm re-indexed all 13 PDFs (~2,000 s each) and
   regenerated the trees with the LLM — which is why two "identical" runs disagreed on 12
   of 15 questions' citations and the gold-citation rate moved 0.667 → 0.4. Store paths
   were also relative, so a run from another directory silently opened an empty store.

## What was changed

- `portal/platform/retrieval/embedding.py` — `vl_embed_batch` / `vl_rerank` now inline the
  page images as `*_b64` when the server refuses the path (`not under an allowed media
  root`, `not found`, or the reranker's upstream 400), and stay inline for the process. A
  client that shares the filesystem is unchanged and pays nothing. The guard is untouched:
  it still refuses arbitrary host paths, and a path this client cannot read either leaves
  the server's error intact. This is the transport the server documents for out-of-root
  callers (`eg2-embedding-server.py:254-257`).
- `scripts/pageindex_tree_ab.py` — `--reuse` defaults on (`--no-reuse` forces a fresh
  index); `work_dir`/`lance_dir`/`pageindex_storage`/out paths resolve absolute and are
  recorded in the receipt (`paths`); arm A reuses its KB only when an **ingest stamp**
  exists, so a KB left behind by a failed ingest is re-ingested instead of searched empty;
  the job carries an `index_key` (model, optimize mode, SDK version).
- `scripts/pageindex_tree_arm.py` — a stored doc is reused only when both the sha256 **and**
  the `index_key` match, and every indexed row records `why` (`no stored doc` /
  `sha changed` / `index config changed` / `reuse disabled`).
- `docs/findings/RAG_INGEST_MEDIA_ROOT_20261210.FINDING.md` — the code walk.

## Which service needs restarting

**`portal5-mcp-rag` only, and it needs a rebuild, not a restart** (`portal/` is baked into
`Dockerfile.mcp`): `./launch.sh rebuild` then `./launch.sh up`. The EG2 embedder
(`:8946`) and the VL reranker (`:8942`) are **unchanged** and need no restart. The
PageIndex A/B runs in-process and needs no restart.

## Orchestrator runs

```bash
# 0. rebuild the RAG MCP with this lane's code (portal/ is baked into the image)
cd /Users/chris/projects/portal-5        # the live checkout
git pull --ff-only
./launch.sh rebuild && ./launch.sh up
docker exec portal5-mcp-rag python -c \
  "import portal.platform.retrieval.embedding as e; print(hasattr(e,'_inline_images'))"
#   -> True   (False == the container is still running the old code; stop and rebuild)

# 1. put a real CIP PDF where the container is allowed to read it
#    (kb_ingest reads PORTAL5_KB_SOURCES_DIR=/app/data/portal5_kb_sources only; that is
#     the documented design, not part of this fix)
docker cp ~/AI_Output/review/trials/pageindex_corpus/cip-005-7.pdf \
  portal5-mcp-rag:/app/data/portal5_kb_sources/proof_media_root/
docker exec portal5-mcp-rag ls -l /app/data/portal5_kb_sources/proof_media_root/

# 2. THE PROOF: a real ingest of that PDF through the live RAG MCP
curl -s -w '\nHTTP %{http_code}\n' -X POST http://127.0.0.1:8921/tools/kb_ingest \
  -H 'content-type: application/json' \
  -d '{"arguments":{"kb_id":"mediaRootProof",
                    "source_dir":"/app/data/portal5_kb_sources/proof_media_root",
                    "rebuild":true}}'
#  before the fix: HTTP 503
#    {"error":"VL retrieval server unavailable: image path not under an allowed media root
#     (check http://localhost:8946/vl/ready)"}
#  after:          HTTP 200 with "files_ingested":1, "pages_added" > 0 (cip-005-7 has 18+ pages)
#  and, once, in `docker logs portal5-mcp-rag`:
#    VL embedder cannot read our media paths; inlining (b64)

# 3. the page is retrievable: kb_search must return a visual row for that PDF
curl -s -X POST http://127.0.0.1:8921/tools/kb_search \
  -H 'content-type: application/json' \
  -d '{"arguments":{"kb_id":"mediaRootProof","query":"electronic access control
       and badge reader requirements","top_k":5}}'
#  after: results[] contains a row with "kind":"visual", "page": <n>, "locator" and a
#  non-null "reranker_prob" — that row exists only if the page image was embedded AND
#  reranked, i.e. both halves of the fix. A 503 here means the rerank half regressed.

# 4. T002 A/B re-run (the baseline for the comparison)
cd /Users/chris/projects/portal-5        # the live checkout (queries are live/fixtures/...)
uv run python scripts/pageindex_tree_ab.py \
  --corpus ~/AI_Output/review/trials/pageindex_corpus \
  --queries live/fixtures/rag_eval_corpus/queries.yaml \
  --llm-model hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k \
  --id-prefix prose-cip,mixed-cip \
  --work-dir ~/AI_Output/review/trials/pageindex_ab
#  expect: summary.incumbent.answered == 15 (was 0), retrieval.hit@1/hit@5 non-null,
#          summary.incumbent.ingest != {"error": ...}
#  FIRST run re-indexes once by design: the copied store's docs carry a sha but no
#  `index` key, so receipt.summary.pageindex.indexing.reused == 0 with every row
#  why="index config changed" (~2,000 s). A SECOND run must show reused == 13 and
#  wall_s in the tens of seconds -- that is the reuse fix, and the same trees are then
#  what make the two runs' gold-citation rates comparable.
#  Do not compare 0.667 with 0.4 as a model signal: those were two different trees.
```

The pre-fix failure is reproducible in one request without a rebuild, if you want the
"before" receipt on the same day:

```bash
curl -s -X POST http://localhost:8946/vl/embed_batch -H 'content-type: application/json' \
  -d '{"items":[{"image_path":"/app/data/portal5_lance/rag_pages/kb1/doc_p0000.png"}]}'
# {"error":"image path not under an allowed media root"}
```

## What the harness's reuse fix does not do

It does not make the PageIndex **answers** deterministic — the arm still samples from a
live model. It removes the tree-regeneration variance, which was the larger term (12 of 15
citations differed between two runs that each built a fresh tree). Any residual drift is
answer sampling and belongs to the T002 comparison, not to this lane.
