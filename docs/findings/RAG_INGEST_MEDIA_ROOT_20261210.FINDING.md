# FINDING — "image path not under an allowed media root" is a container/host path split

**Lane:** `lane/rag-media-root-20261210` · **Base:** `cae57f6e523a` · **Date:** 2026-12-10
**Brief:** `coding_task/generated/BRIEF_RAG_INGEST_MEDIA_ROOT_20261210.md`
**Status:** code walk complete; fix in the same lane (see `…RESULT.md`).

## The error

`scripts/eg2-embedding-server.py:290` rejects any `*_path` input whose realpath is not
under `_MEDIA_ROOTS` (`:257`) — `AI_OUTPUT_DIR` (here `/Users/chris/AI_Output`), `/Volumes/data01`,
and `tempfile.gettempdir()`. The guard is load-bearing: it is what stops a caller from
making the embedder read an arbitrary host file. It is not the defect.

## Where the page image path comes from

`kb_ingest` → `portal/platform/retrieval/pipeline.py:143`
`vl_embed_batch([{"image_path": img} …])`, where `img` is the path `render_pages` wrote
the PNG to:

```python
# portal/modules/research/tools/rag_multimodal.py:58
_PAGES_DIR = Path(os.environ.get("RAG_PAGES_DIR", os.path.join(_store.LANCE_DIR, "rag_pages")))
# portal/platform/retrieval/store.py:24
LANCE_DIR = os.environ.get("PORTAL5_LANCE_DIR", "/Volumes/data01/portal5_lance")
```

The client then posts that string unchanged to `VL_RETRIEVAL_URL` (`embedding.py:82`)
as `{"image_path": …}`. Nothing translates it. So the path the embedder is asked to
open is exactly the path the *writer* used — which is only correct when writer and
embedder share a filesystem namespace.

## Production: they do not share one

`deploy/portal-5/docker-compose.yml` `mcp-rag` sets `PORTAL5_LANCE_DIR=/app/data/portal5_lance`
on a **named Docker volume** (`portal5-lance:`, declared at `:1036`), and
`VL_RETRIEVAL_URL=http://host.docker.internal:8946/vl` — the EG2 embedder is a *host*
launchd process (`com.portal5.eg2-embedding`, `scripts/native-mcp-service.sh:125-141`, which
exports `AI_OUTPUT_DIR` but no `EG2_MEDIA_ROOTS`/`TMPDIR` override).

Therefore, for every `kb_ingest` of a PDF that goes through the compose stack:

1. the page PNGs are written to `/app/data/portal5_lance/rag_pages/<kb>/…` **inside the container**;
2. that string is posted as `image_path`;
3. the host embedder realpaths `/app/data/portal5_lance/…` → not under any allowed root → 400.

Verified live against the running embedder (read-only probe, no state changed):

```
$ curl -s -X POST http://localhost:8946/vl/embed_batch \
    -d '{"items":[{"image_path":"/app/data/portal5_lance/rag_pages/kb1/doc_p0000.png"}]}'
{"error":"image path not under an allowed media root"}          # ← the receipt's message

$ curl -s -X POST http://localhost:8946/vl/embed_batch \
    -d '{"items":[{"image_path":"/Volumes/data01/portal5_lance/rag_pages/kb1/doc_p0000.png"}]}'
{"error":"image not found: /Volumes/data01/portal5_lance/rag_pages/kb1/doc_p0000.png"}
```

The second call passes the root guard (it is under `/Volumes/data01`) and then reports
the file missing — because the pages are in a Docker named volume, not at that host
path at all (`ls /Volumes/data01/portal5_lance/rag_pages` → no such directory). So this
is not "the root is too narrow"; the host embedder cannot see the file by *any* path.

The server's own contract already says what a client in another namespace must do
(`eg2-embedding-server.py:254-257`): *"Server-side `*_path` inputs are only honoured
under these roots. Everything else must arrive as `*_b64`."* The retrieval client is the
one violating that contract. Verified live that the b64 transport embeds a real page:

```
$ POST /vl/embed_batch {"items":[{"image_b64": <rendered cip-005-7 p4 png>}]}
dim 768 count 1
```

**Consequence:** multimodal RAG over PDFs is broken for every user of the compose stack,
not only for the A/B harness: `kb_ingest` returns 503 with the message above on the first
page-image batch, after the text chunks are already embedded.

## The A/B harness hit the same class, from the repo tree

`scripts/pageindex_tree_ab.py:201` sets `rm._PAGES_DIR = Path(a.lance_dir) / "rag_pages"`,
and `a.lance_dir` defaults to `<work-dir>/lance` (`:478`). The 2026-12-10 runs wrote their
pages to `/Users/chris/projects/portal-5/coding_task/scratch/pageindex_ab/lance/rag_pages/pageindexAb/`
— a repo path, under no allowed root, so the same 400. Both receipts
(`~/AI_Output/review/trials/pageindex_ab/receipt.json`, `coding_task/scratch/pageindex_ab/receipt.json`)
carry `incumbent_arm_a_error: "ingest: VL retrieval server unavailable: image path not under
an allowed media root …"`, `incumbent.answered 0`, `errors 15`, `incumbent_ingest 11.5 s`.

## Second finding: the PageIndex arm was told not to reuse

`arm_b_result` shows `indexing: {indexed: 13, reused: 0}` on both runs, and both
`job.json` files carry `"reuse": false` — the arm never consulted its store, so the 13
PDFs were re-indexed (~2,000 s each run). Two defects make that silent:

- `--reuse` is opt-in (`pageindex_tree_ab.py:467` before this lane's fix), and the flag also
  gates arm A's LanceDB reuse; `_index_corpus(..., job.get("reuse", True))` therefore
  receives `False` whenever the operator does not pass the flag by hand.
- `--work-dir`, `--lance-dir` and `--pageindex-storage` were kept as *relative* paths
  (`pageindex_tree_ab.py:483-496`), so the store a run reuses is resolved against the
  process cwd; a run from a different directory silently starts from an empty store.

## Consequence for the citation-rate drift (0.667 → 0.4)

The PageIndex tree is **regenerated by the LLM on every run** when the store is not
reused. The two 2026-12-10 `arm_b_result.json` files disagree on the citations of 12 of
15 questions (3 identical), which is a property of two *different* trees, not of
sampling noise alone. Reuse keyed on document sha is what makes the arm reproducible
between runs; without it the reported gold-citation rate has no stable denominator.
