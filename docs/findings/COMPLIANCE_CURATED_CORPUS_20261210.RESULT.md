# RESULT — compliance curated corpus (wave 1, brief 1)

**RESULT:** DONE (code complete, gates green, live proof is the orchestrator's).

## What changed

- `portal/modules/compliance/data/curated/nerc_cip_requirements_v1.json` — the curated
  corpus: 293 rows (255 register rows + 38 page rows the register omits), every row
  `CURATED`, with page citation, source PDF hash and per-row curation evidence
  (`candidates`, `matched`, `reconciliation`).
- `portal/modules/compliance/data/curated/README.md` — method, counts, field meaning,
  source hashes, maintenance command.
- `portal/modules/compliance/core/curated_corpus.py` — page reading (pdfplumber),
  corpus loader, `requirement_text()` (curated first, register fallback, labelled
  `source`), and `diff_revision()` / `python -m …curated_corpus diff --pdf <file>`.
- `portal/modules/compliance/tools/compliance_mcp.py` — `compliance_requirement`'s
  register path now serves the curated text (`text_source: "curated"`).

## Counts

| Standard | Rows | CURATED | ADJUDICATE |
|---|---|---|---|
| CIP-002-5.1a | 33 | 33 | 0 |
| CIP-003-8 | 41 | 41 | 0 |
| CIP-003-9 | 46 | 46 | 0 |
| CIP-004-7 | 25 | 25 | 0 |
| CIP-005-7 | 15 | 15 | 0 |
| CIP-006-6 | 17 | 17 | 0 |
| CIP-007-6 | 25 | 25 | 0 |
| CIP-008-6 | 16 | 16 | 0 |
| CIP-009-6 | 13 | 13 | 0 |
| CIP-010-4 | 15 | 15 | 0 |
| CIP-011-3 | 6 | 6 | 0 |
| CIP-012-2 | 6 | 6 | 0 |
| CIP-013-2 | 11 | 11 | 0 |
| CIP-014-3 | 24 | 24 | 0 |

- 255/255 register rows are present and `CURATED`.
- 49 rows differ from the automated register text; the page text rules in each. Two
  examples: `CIP-002-5.1a Attachment 1 Part 2.9` (the register appended the 2.5 table to
  the 2.9 statement), and the CIP-003-8/9 R1 Parts 1.x.x (the register drops each
  item's terminating `;`).
- ADJUDICATE list is empty: `coding_task/scratch/curation_adjudicate.json` is `[]`.

Curation reconciliation, by source:

| Reconciliation | Rows |
|---|---|
| page text agrees verbatim | 276 |
| page-break join across pages | 17 |

## Spot-check sample (for the operator's page comparison)

| Part | Page | First 120 characters |
|---|---|---|
| CIP-002-5.1a Attachment 1 Part 2.5 | 15 | Transmission Facilities that are operating between 200 kV and 499 kV at a single station or substation, where the statio |
| CIP-003-8 R1 Part 1.1.7 | 5 | Configuration change management and vulnerability assessments (CIP-010); |
| CIP-003-9 R2 | 4-5 | Each Responsible Entity with at least one asset identified in CIP-002 containing low impact BES Cyber Systems shall impl |
| CIP-003-9 Attachment 1 Part 3.1 | 21 | Permit only necessary inbound and outbound electronic access as determined by the Responsible Entity for any communicati |
| CIP-004-7 R2 Part 2.1 | 6-7 | Training content on: 2.1.1. Cyber security policies; 2.1.2. Physical access controls; 2.1.3. Electronic access controls; |
| CIP-004-7 R6 Part 6.1 | 15 | Prior to provisioning, authorize (unless already authorized according to Part 4.1.) based on need, as determined by the  |
| CIP-005-7 R2 Part 2.5 | 11 | Have one or more method(s) to disable active vendor remote access (including Interactive Remote Access and system-to-sys |
| CIP-006-6 R1 Part 1.10 | 10 | Restrict physical access to cabling and other nonprogrammable communication components used for connection between appli |
| CIP-007-6 R2 Part 2.2 | 10 | At least once every 35 calendar days, evaluate security patches for applicability that have been released since the last |
| CIP-008-6 R4 Part 4.2 | 12 | After the Responsible Entity's determination made pursuant to documented process(es) in Requirement R1, Part 1.2, provid |
| CIP-009-6 R3 Part 3.2 | 10 | No later than 60 calendar days after a change to the roles or responsibilities, responders, or technology that the Respo |
| CIP-010-4 R1 Part 1.5 | 7-8 | Where technically feasible, for each change that deviates from the existing baseline configuration: 1.5.1. Prior to impl |
| CIP-011-3 R1 Part 1.1 | 5 | Method(s) to identify BCSI. |
| CIP-012-2 R1 | 2 | The Responsible Entity shall implement, except under CIP Exceptional Circumstances, one or more documented plan(s) to mi |
| CIP-014-3 R3 Part 3.1 | 5 | If a Transmission station or Transmission substation previously identified under Requirement R1 and verified according t |

## Verification (offline; the live run is the orchestrator's)

- `uv run python -m portal.modules.compliance.core.curated_corpus diff --pdf <each of the 14 source PDFs>` → `review: []`, exit 0 for every standard.
- Mutating one corpus row in a scratch copy and re-running the diff → `CHANGED` for that row only, proving the command detects change.
- `compliance_requirement("CIP-007-6 R2 Part 2.2")` against a copy of the provided store
  copy (`COMPLIANCE_DB_PATH=coding_task/scratch/store_probe.db`) returns
  `text_source: "curated"` with the curated text.

## UNPROVEN

- The live compliance MCP service has not been restarted or called; `text_source:
  "curated"` is proven only through the in-process call above, not over :8937.
- No live gap-analysis run against the curated corpus (brief 2 is the orchestrator's).
- Curation method boundary: each row was machine-read from its page and machine-checked
  against the two page-text readers and the cell readings; I inspected every register
  disagreement (49), every page-break join (17) and the spot-check sample, but did not
  manually re-type all 293 rows. The operator's spot-check is the independent check on
  the 206 rows where the register already agrees.

## ORCHESTRATOR RUNS

```bash
# rebuild + up so the MCP image carries the corpus, then read one Part over HTTP
./launch.sh rebuild && ./launch.sh up
curl -s -X POST http://127.0.0.1:8937/tools/compliance_requirement \
  -H 'content-type: application/json' \
  -d '{"requirement":"CIP-007-6 R2 Part 2.2"}' | python3 -c \
  'import json,sys; p=json.load(sys.stdin)["parts"][0]; print(p["text_source"]); print(p["verbatim_text"])'

# maintenance command against the current revision: expect review []
uv run python -m portal.modules.compliance.core.curated_corpus diff \
  --pdf portal/modules/compliance/data/cip_pdfs/cip-007-6.pdf
```

Worked: `text_source` is `curated` and the verbatim text begins “At least once every 35
calendar days…”. Not worked: `text_source` is `register`/`unavailable`, or the tool
serves the old register text.

## OPEN / RISK

- **Complexity `--gate` budget:** `uv run python3 scripts/complexity_report.py --gate`
  now fails on `committed_blob_bytes` 2,462,330 > ceiling 1,873,616. The 609,969-byte
  corpus is the whole increase (the tree was 1,852,361, a 21 KB margin). This is the
  operator's budget decision (`config/complexity_budget.yaml` was not edited): either
  raise the ceiling to census + 5% (~2,585,447) with a reason, or accept. `--test-budget`
  passes and no other gated total moved. The full complexity gate is not in CLAUDE.md's
  push/CI blocking set (only `--test-budget` is).
- Source quirk kept verbatim: `CIP-010-4 R3` says “CIP-010-3 Table R3” in the PDF itself.
- `CIP-002-5.1a Attachment 1 Part 2.5` carries the criterion's table rows (the table is
  part of the requirement text on the page).
- The corpus builder (`coding_task/scratch/build_corpus.py`) is scratch, not committed:
  the corpus is a one-time curated artifact and the diff command is the ongoing tool.
