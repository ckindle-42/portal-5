# Curated NERC CIP requirement corpus v1

One-time curated copy of the requirement text of the NERC CIP standards in
`../cip_pdfs/`, built 2026-12-10. This is the authoritative text the compliance read
tools serve first; `data/nerc_cip_register.json` is the fallback and
`portal/modules/compliance/core/curated_corpus.py diff` is the change-detection tool.

## Method

Each row was read off the source PDF page as text — reflowed across line breaks,
typographic glyphs normalised, never paraphrased — and reconciled against every
candidate reading:

- `register.verbatim_text` — the automated register's text (`data/nerc_cip_register.json`)
- `docling.table_cell` / `pdfplumber.table_cell` — the table cell each reader extracts
- `pdfplumber.page_text` / `pypdfium2.page_text` — the page text of two independent readers

`nodes[].curation.candidates` records which candidates agree with the row;
`nodes[].curation.matched` names them, and `nodes[].curation.reconciliation` records the
join made (page-break join, table cell, hyphen normalisation). A row is `CURATED` only
when at least one independent page-text reader reproduces it; no row was left for
adjudication in v1 (an unsettled row would be listed in
`coding_task/scratch/curation_adjudicate.json` instead).

Parts the register omits are present because the page carries them (for example
`CIP-003-8 R1 Part 1.1`, the CIP-002 Attachment 1 rating sections). Requirement-level
rows carry the lead-in statement; a Part row carries its lead-in in `lead_in_text`.

## Fields

`id`, `standard`, `requirement`, `part`, `granularity`, `verbatim_text`,
`applicable_systems`, `measure_text`, `lead_in_text`, `pages`, `lead_in_pages`,
`measure_pages`, `effective` (`state`, `valid_from`, `valid_to`), `violation_risk_factor`,
`time_horizon`, `source_pdf`, `source_sha256`, `curation`.

Effective/inactive dates come from the register's lifecycle table (the implementation
plan dates); `state` is the register's lifecycle state.

## Counts (v1)

- 255 of 255 register rows, all `CURATED`
- 293 rows total: 243 Parts/Sections, 50 requirement lead-ins
- 0 rows for adjudication

Source PDF SHA-256 values are in the corpus header (`source_pdfs`).

## Maintenance

```bash
uv run python -m portal.modules.compliance.core.curated_corpus diff --pdf <new revision>.pdf
```

Prints `ADDED`, `CHANGED`, `REMOVED` Parts with the changed fields. `CHANGED`/`REMOVED`
are what a new NERC revision must be reviewed against; the command exits 1 when the
review list is non-empty.
