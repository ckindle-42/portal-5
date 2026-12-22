# EXTRACTOR_AB_CONTROL_ARM_20261210 — DOC1 control arm on the pinned docling

Roadmap item: [documents] Run the Docling vs MinerU A/B on the pinned docling
(`docs/research/IMPROVEMENT_20261207.md` item 9). Protocol:
`docs/EXTRACTOR_AB_PROTOCOL_V1.md`. Harness:
`portal/modules/extractor_ab/harness.py`. Run at HEAD `20d2c629d72e`
(2026-12-10, macOS arm64), from a worker lane; the MinerU arm and the judged
comparison are the orchestrator's (§6 below).

## 1. What ran

Control arm only (`--skip-mineru`), first document of the protocol corpus,
env gate on (no `config/portal.yaml` edit; module stays
`extractor_ab.enabled: false`):

```bash
PORTAL_ENABLE_EXTRACTOR_AB=1 uv run python -m portal.modules.extractor_ab \
  --skip-mineru --limit 1 \
  --corpus-dir /Users/chris/projects/portal-5/portal/modules/compliance/data/private/nerc_official \
  --out coding_task/scratch/extractor_ab/run-control
```

Arm A is the production extraction path verbatim:
`portal.platform.retrieval.extraction.read_document`
(`portal/platform/retrieval/extraction.py:33`) → the research module's
`_docling_document` (`portal/modules/research/tools/rag_mcp.py:119`) →
compliance `capture_document` / `fidelity_report`
(`portal/modules/compliance/core/capture.py:339,395`). Corpus is read-only
to the harness; all writes went to the run directory.

## 2. Receipt (verbatim numbers)

| Field | Value |
| --- | --- |
| Document | `cip-002-5.1a.pdf` — 37 pages, 798,314 bytes |
| sha256 | `747e1ac250b975a2adfcff032fa09614c60eb625d834df2baa4cb6b01fcbe571` |
| docling version | 2.156.0 (receipt, `uv.lock`, and installed venv all agree) |
| status | ok |
| markdown_chars | 94,930 |
| harness table grid | 8 tables, 40 rows, 226 cells (174 non-empty) |
| harness table pages | 9, 10, 11, 12, 15, 18, 33, 34 |
| arm seconds (incl. capture + fidelity) | 39.37 (converter log: 21.40 s) |
| fidelity characters / sections | 77,107 / 386 (154 prose, 192 list_item, 8 table, 32 table_row) |
| fidelity character coverage | 100.0% — no gaps, overlaps, missing pages |
| fidelity reader strings absent | 0 of 420 |
| score pages rendered (150 dpi) | 8 — `cip-002-5.1a/page-{009,010,011,012,015,018,033,034}.png` |
| mineru | skipped by flag |

The harness grid count (40 rows) and the capture fidelity count (32
`table_row` sections) count differently; both are reported as recorded.
Per protocol §1 these numbers are orientation, never a verdict — two
extractors can emit the same row count while getting different cells right.

## 3. Pin state at HEAD

`pyproject.toml:130` declares `"docling>=2.156.0"` (a floor, in the `rag`
extra); `uv.lock` resolves docling 2.156.0; the venv has 2.156.0 with
transformers 5.27.0. `IMPROVEMENT_20261207.md:50` says pyproject "still
documents docling `>=2.99.0` as a ceiling" — stale against HEAD; the floor
moved and there is no documented ceiling at HEAD. No pin was touched by
this run, satisfying "do not bump docling into this venv".

## 4. Pipeline walk (changes nothing)

The harness is an offline CLI over files. It does not call the Pipeline:
no routing, load guard, engine, or fallback involvement. Its only
platform touchpoints are registry entries —
`portal/platform/modules.py:38` (`extractor_ab` module id) and
`portal/platform/inference/config.py:44`. No code change was needed or
made; the harness and protocol were already complete at HEAD.

## 5. What this proves, and what it does not

Proves: the harness runs end-to-end on the pinned docling against real
corpus bytes at this HEAD, and the production extraction path yields a
fidelity-clean capture of `cip-002-5.1a.pdf` (100% character coverage,
zero absent reader strings). Does not prove: anything about MinerU, and
nothing about cell-level correctness — the judged comparison of protocol
§4 (row completeness, cell text fidelity, structure preservation against
the rendered pages, by a judge who produced neither output) is still
owed. The full A/B is also not run: MinerU's isolated venv bootstrap and
~2.5 GB model download plus MLX inference are orchestrator-owned runs
(long-running, memory-heavy), and a worker-produced output cannot be
judged by the same session per §4.

## 6. Orchestrator runbook

Run from the live checkout (its default corpus path exists there; in a
worktree pass `--corpus-dir` explicitly as in §1). First MinerU use
bootstraps `coding_task/scratch/extractor_ab/run-<stamp>/venv-mineru`
and downloads the MinerU2.5 VLM weights:

```bash
PORTAL_ENABLE_EXTRACTOR_AB=1 uv run python -m portal.modules.extractor_ab --limit 3
# then, full corpus:
PORTAL_ENABLE_EXTRACTOR_AB=1 uv run python -m portal.modules.extractor_ab
```

Before reading any table number, check the receipt's
`engines.mineru.backend` and `installed_version` (protocol §1): the run
must actually be the `vlm-auto-engine` MLX path; a silent fall to the
classical `pipeline` backend answers a different question and is a
finding, not "MinerU". A win for arm B is a dimension margin that
survives reading the actual cells against `score_pages/` (report
per-table examples with page numbers); a tables-win / prose-loss split
is a composition decision, not a swap (protocol §5). Adoption stays
gated on the AGPL-3.0 license decision and τ re-derivation
(`VL_TEXT_GATE`; `KNOWN_LIMITATIONS.md` `P5-VL-RETR-002` / `T2-RAG-TAU-001`,
shipped default 0.88).

## 7. Disposition

Control-arm baseline recorded; roadmap item 9 remains open until the
MinerU arm runs and the §4 judging is done. No production code, pin,
seat, model, or routing change.
