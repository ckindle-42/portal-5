# EXTRACTOR_AB_RESULT_20261227 — Docling vs MinerU 4.5: keep Docling

Protocol: `docs/EXTRACTOR_AB_PROTOCOL_V1.md`. Harness: `portal/modules/extractor_ab/harness.py`.
Corpus: the 36 CIP standards, 733 pages, 0 scan-like. Docling 2.159.2; MinerU 4.5.6
(docvortex 0.10.1) in an isolated venv. Component-level run on the live corpus.

**Decision: Docling stays the extractor for born-digital compliance PDFs.**

| Arm | Table words found in tables | Words not in the source | Extraction time |
| --- | --- | --- | --- |
| Docling | 99.68% | 5 / 86,665 | 249 s |
| MinerU `standard` (default) | 91.21% | 3,888 / 79,081 | 1,128 s |
| MinerU `flash` | 87.29% | 6,769 / 79,985 | 37 s (3 parallel) |

Truth is the PDF's own words inside tables located by pymupdf, not either arm's output.
This is a word-level score, not the per-table 0 / 0.5 / 1 judging of protocol §4; the
disputed pages were checked by eye against renderings. Other tests overlapped the runs,
so times are approximate.

## What goes wrong in MinerU

- Drops the space at a line wrap inside a cell: `High impact BCSand their associated`
  (`cip-009-7`, Part 1.5).
- Splits words on `cip-006-6`: `Ap p l ica b l e Syste m s`. The page renders normally.
- Returned the VSL table on `cip-002-8` page 7 as loose text.

## Setup causes ruled out

- Tier: `flash` beat `standard` on `cip-002-8` (96.5% vs 53.1%) but lost overall.
  `advanced` scored 94.0% / 91.4% / 82.8% on `cip-002-8` / `cip-009-7` / `cip-006-6`
  and took 134-215 s per document.
- Text mode: `standard` already used the PDF text layer. Forced OCR on `cip-009-7`
  scored 90.9% against 94.7%.
- Release: 4.4.6 (docvortex 0.8.13) glues words the same way on three documents.

## Not covered

Scans, photographs and formulas. If scanned documents enter the corpus, that is a new
question. MinerU 4 is no longer AGPL: it uses the MinerU Open Source License (Apache 2.0
plus commercial thresholds and an online-service attribution term).
