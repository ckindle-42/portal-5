# EXTRACTOR_AB_PROTOCOL_V1 — scoring the DOC1 extractor A/B

Governing brief: `coding_task/BRIEF_DOC1_EXTRACTOR_AB_20261206.md` · source:
`docs/research/IMPROVEMENT_20261205.md` §2.9 (roadmap DOC1) · harness:
`portal/modules/extractor_ab/harness.py` · module switch:
`modules.extractor_ab.enabled` in `config/portal.yaml`.

The harness measures; this protocol decides. The harness's per-arm numbers
(characters, table counts, rows, cells, page coverage, seconds) are
**orientation**, never a verdict: two extractors can emit the same number of
table rows while getting different cells right. Every quality statement below
is a judged comparison against the rendered page, by an operator or an
independent model that did not produce either output.

## 1. What is compared

One run = one corpus slice, both arms, same PDFs. The control arm is the
production extraction path, exactly as deployed:

- **Arm A (control)** — pinned docling, via
  `portal.platform.retrieval.extraction.read_document` (the
  `rag_mcp._docling_*` chain) instrumented by
  `portal.modules.compliance.core.capture` (`capture_document` /
  `fidelity_report`). Its fidelity block in the receipt is the production
  instrument's own receipt, not a harness invention.
- **Arm B (candidate)** — MinerU 4 (`--mineru-spec`, default `mineru>=4.5,<5`) in an
  isolated uv venv, called through its Python API. Default tier `standard` (small
  models plus VLM); `--mineru-tier` selects `flash`, `basic` or `advanced`.

**Record which tier actually ran before reading any table number.** The receipt's
per-document `mineru.ran` and `engines.mineru.installed_version` are the ground truth.
Result of the first full run: `docs/research/EXTRACTOR_AB_RESULT_20261227.md`.

## 2. Corpus selection

Default: every `cip-*.pdf` standard in
`portal/modules/compliance/data/private/nerc_official` (implementation plans,
technical rationales and RSAWs excluded by suffix — they are supporting
artifacts, not the table-heavy standards the question is about). Sorted, so a
`--limit N` slice is deterministic. The receipt records each document's
sha256; a re-run over different bytes is a different run and must be labelled
as one. Corpus artifacts are private (never in Git); the harness reads them
and writes only to its run directory.

## 3. Scan-like pages

A page is scan-like when its embedded text layer carries fewer than 32
characters (`SCAN_TEXT_FLOOR_CHARS` in the harness; a stated, mechanical
definition, measured with pymupdf). Scan-like pages and every table-bearing
page from either arm are rendered to PNG (`score_pages/`, 150 dpi) — these
renderings are the judge's input, so nobody scores from either extractor's
own output.

## 4. Judged dimensions

For each **table** (a `Part | Applicable Systems | Requirements | Measures`
requirements block, a VSL table, a version-history table), the judge opens the
rendered page and the two extracted renditions side by side and scores each
arm 0 / 0.5 / 1 per dimension:

1. **Row completeness** — every source row present; no row silently dropped or
   merged across a page break.
2. **Cell text fidelity** — cell text verbatim (whitespace and hyphenation
   aside); numbers, dates and cross-references exact.
3. **Structure preservation** — which Measure belongs to which Part survives;
   columns not re-ordered into ambiguity; header rows recognised as headers.

Table score = mean over dimensions; per-corpus table score = mean over tables
with the per-table spread reported, not just the mean.

For each **scan-like page**, score 0 / 0.5 / 1 on: heading recovered, body
prose recovered at reading order, and garbled-character rate (visible
mis-recognitions per page: 0, ≤3, >3).

Anything neither arm extracted from (a page both miss entirely) is reported as
a shared miss and excluded from neither arm's denominator — shared misses are
the corpus's difficulty, not a tie.

## 5. Decision rule

- Arm B wins a dimension only by a margin that survives reading the actual
  cells: one genuinely recovered `Measure` column outranks ten ties. Report
  per-table examples with page numbers for every claimed win or loss.
- If arm B wins on tables while arm A wins on prose fidelity or reading
  order, the answer is a composition question (per-document or per-section
  routing), not a swap — say so and stop; adoption is a separate decision.
- **Adoption is out of scope for the harness verdict.** Two gates stand
  outside it: MinerU 4 ships under its own Apache-based license (terms are an operator decision,
  recorded in the receipt as `engines.mineru.license`), and any extraction
  change invalidates `VL_TEXT_GATE` — τ re-derivation is mandatory before any
  adoption touches an index (`KNOWN_LIMITATIONS.md` `P5-VL-RETR-002`).

## 6. Running it

```bash
portal module enable extractor_ab --yes      # or export PORTAL_ENABLE_EXTRACTOR_AB=1
uv run python -m portal.modules.extractor_ab --limit 3   # first slice; inspect receipt.json
uv run python -m portal.modules.extractor_ab             # full standards corpus
portal module disable extractor_ab --yes
```

First MinerU use downloads its models (~1.5 GB; disk and network required; set
`MINERU_HOME` to choose where). `--skip-mineru` runs the control arm alone (useful to re-derive the
docling baseline); `--no-render` skips score-page rendering. The run
directory (`coding_task/scratch/extractor_ab/run-<stamp>/`) holds `receipt.json`,
`docling/`, `mineru/`, and `score_pages/`.
