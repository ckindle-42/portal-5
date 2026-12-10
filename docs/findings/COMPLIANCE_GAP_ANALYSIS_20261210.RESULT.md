# RESULT — policy-vs-requirement gap analysis (wave 1, brief 2)

**RESULT:** DONE — the CLI was already committed and merged (`2e0f883c8`,
`feat(compliance): add element-level policy gap analysis CLI`, present in `main`). This
lane verifies it against the brief and the curated corpus; no code change was needed.
Live model runs and two-family blind grading are the orchestrator's.

## What the committed CLI does (verified by reading the code)

- `compliance-gap --requirement "CIP-007-6 R2" --store <db> --out <json|md>` (entry point
  in `pyproject.toml`; `gap_analysis/cli.py`), plus `--revalidate <report-id>`.
- Policy side: `candidates.py` calls the existing hybrid `search_service.search` with
  `jurisdiction="internal"` (operator documents only), top-k from
  `config/compliance/gap_analysis.yaml`, resolves sections, and offers at most `top_k`
  full sections to the judge.
- Per element (applicability, actor, action, timeframe, evidence): `seats.py` asks the
  reading-seat model through the Pipeline with a strict Pydantic schema and the
  instructions in the system message (`JUDGE_SYSTEM`), and records every call's model,
  served model, correlation id, prompt/completion tokens and estimated context. Quotes
  must locate verbatim in the section; a quote that does not locate is downgraded to
  PARTIAL. `MiniCheck` (`bespoke-minicheck`, model name from the config) scores the
  policy quote against the claim; unsupported or unavailable means PARTIAL, never
  COVERED.
- Conflicts: the judge returns candidate-index pairs whose grounded statements are
  incompatible (e.g. a different timeframe for the same action); `_conflicts` verifies
  each pair with MiniCheck and records `cross_document` from the two document revision
  ids.
- Context: `Seats.fit` drops trailing candidates until the estimated prompt is within
  `context.max_tokens` (16000); the report's `context.calls_over_budget` counts any call
  whose estimated or actual prompt exceeds it.
- Report: obligation table by element, gaps + a recommendation per non-covered element
  (`_recommend`), quotes from both sides, citations; typed records in `gap_records` with
  `standard_revision_id`, `document_revision_id` and requirement-text hash. `store.revalidate`
  reports `NEEDS-REVALIDATION` when the requirement text/atoms, the requirement's
  governing revision, a quoted document revision, or the quote's offsets change.
- Requirement text: `elements.requirement_text` reads
  `data/curated/nerc_cip_requirements_v1.json` when it exists (now committed on this
  lane) and falls back to the register, labelling `source`.

## Offline verification on this lane

Against a copy of the provided store (`coding_task/scratch/store_gap_probe.db`):

- `requirement_scope.resolve` leaves: CIP-007-6 R2 → Parts 2.1–2.4; CIP-004-7 R4 →
  4.1–4.3; CIP-010-4 R1 → 1.1–1.6.
- Every resolved Part's `requirement_text(...).source` is `curated`, and the five
  elements are populated (e.g. `CIP-007-6 R2 Part 2.2` timeframe “At least once every 35
  calendar days”).
- `uv run compliance-gap --help` prints the brief's flags.
- `uv run compliance-gap --requirement "CIP-007-6 R99" --store <copy> --out /tmp/gap.json`
  makes no model call, writes a `failed` report naming the missing register node, and
  exits 1.

## UNPROVEN

- No live judge or MiniCheck call: the Pipeline reading seat and `bespoke-minicheck`
  were not exercised (the brief says the orchestrator runs models live).
- No gap report exists, so the measurable target (every element COVERED/PARTIAL/MISSING/
  CONFLICTING with two-sided quotes and a recommendation per gap for CIP-007-6 R2,
  CIP-004-7 R4 and CIP-010-4 R1) is not demonstrated here.
- Two-family blind grading and operator review are the orchestrator's.

## ORCHESTRATOR RUNS

```bash
# work on a copy: the CLI writes the report into the store
cp <live compliance store> coding_task/scratch/gap_store.db
for req in "CIP-007-6 R2" "CIP-004-7 R4" "CIP-010-4 R1"; do
  slug=$(echo "$req" | tr ' ' '-')
  uv run compliance-gap --requirement "$req" \
    --store coding_task/scratch/gap_store.db \
    --out "/tmp/gap-$slug.json" --out "/tmp/gap-$slug.md"
done
```

Worked: exit 0 with `status: complete`; `summary.elements_by_status` covers every element
of every leaf Part; each non-covered element has a recommendation; every evidence row
has a located policy quote and a MiniCheck score; `context.calls_over_budget` is 0 and
`max_estimated_context_tokens` ≤ 16000; every obligation's `text_source` is `curated`.
Not worked: `status: failed`, an element `UNRESOLVED`, a gap without a recommendation, a
`calls_over_budget` above 0, or `text_source: register`.

Re-check a stored report: `uv run compliance-gap --revalidate <report_id> --store <copy>`
→ `status: CURRENT`; change a quoted document revision and it must read
`NEEDS-REVALIDATION` for the affected records.

## OPEN / RISK

- `gap_analysis/elements.py` carries its own small corpus loader (`_curated_nodes`) in
  addition to `curated_corpus.load_corpus`; both read the same file and shape today.
  Consolidating them is a follow-up, not required by the brief (“behind one function” is
  satisfied by `requirement_text`).
- `obligation_atoms` in the store copy holds one misparsed actor for
  `CIP-010-4 R1 Part 1.1` (“Develop a baseline configuration, …”); the majority actor for
  the Part is still “Each Responsible Entity”, so the element is right, but the atom text
  is a store-side defect worth a separate look.
- The `CIP-010-4 R3` PDF itself says “CIP-010-3 Table R3”; the curated row keeps that
  verbatim.
