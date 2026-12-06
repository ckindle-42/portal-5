# REGISTER_COMPLETENESS_V1 — P4 before → after

**Task:** `TASK_CIP_REGISTER_COMPLETENESS_V1` Phase 4 (commits `1d314ca0a` P1 →
`4d697b7f1` P2 → `df7157ad6` P3 → `19858af78` P4 → `74f197ffd` P5 → `295a165ed` P6).
**Scope of this file:** the P4 re-run numbers the commit message points at, plus a
HEAD re-read. Coverage / planted / diff figures below are taken from the P4 commit
message (`19858af78`); register shape is re-derived from the committed
`nerc_cip_register.json` at the named commits. No live stack run is claimed here —
the orchestrator owns live proof.

---

## 1. Register size

| when | nodes | parts | evidence |
|---|---:|---:|---|
| pre-P1 (`1d314ca0a^`) | **152** | **130** | `git show 1d314ca0a^:portal/modules/compliance/data/nerc_cip_register.json` |
| pre-P4 (`19858af78^`, after P1+P2) | 210 | 188 | same path at that commit |
| P4 (`19858af78`) | **254** | **232** | P4 commit message + register at `19858af78` |
| P5 (`74f197ffd`) | 254 | 232 | register at `74f197ffd` |
| **HEAD (`c4363236b`)** | **255** | **234** | live read of `nerc_cip_register.json` |

HEAD is +1 node / +2 parts vs P4 because a later, unrelated compliance commit
(`95f628049` “complete regulatory semantics”) touched the register after P6.
P4’s own before→after is **152 → 254**.

Fidelity at HEAD (not the old `n_missing` round-trip):

- `fidelity.n_extracted = 255`, `n_fidelity_failed = 0`, `n_fidelity_verified = 255`
- `completeness.n_missing = 0`, `incomplete_standards = []`
- every `denominator_source_by_standard` starts with `document:` — never `extractor`

---

## 2. What P4 changed in the extractor

From `19858af78`:

- **`_cip003_attachment1`** — CIP-003 Attachment 1’s low-impact plan sections
  (1–5 on CIP-003-8, 1–6 on CIP-003-9) land as register Parts with sub-parts.
  Section nodes carry the lead-in only, not the whole section body.
- **`_norm`** — `_RUNHDR_RE` widened to catch `"... Page N"`; new `_PAGE_MARK_RE`
  strips `Attachment N M` / `Page N of M` page-break splices. Removed 4 spurious
  “substantive” diff rows; no verbatim obligation text changed.

---

## 3. Coverage by enumeration

| metric | before (pre-P4) | after (P4) | delta |
|---|---:|---:|---|
| applicable cells | 116 | **147** | +31 |
| gaps | — | — | **+31, ALL newly-visible** |
| R-level rows replaced by Parts | — | — | 9 |

**Newly-visible ≠ new.** Every one of the +31 gaps was always uncovered; before
P4 the register could not name them, so the matrix had no row to mark. An SME
reading the jump as a regression is mis-reading a denominator fix. No gap in this
delta is a regression against previously-covered ground.

---

## 4. Planted corpus — Full-Gap recall

| | before | after (P4) |
|---|---:|---:|
| Full-Gap recall | 0.8 | **1.000** |
| denominator (stated) | 4 planted holes | **4 planted holes** |

Movement off the pre-fix 0.8 is the **OT-POL-012 retarget (P2)**, not a scorer
change. Recall is still measured against the planted holes the corpus declares —
state the denominator every time it is reported (anti-pattern: bare 1.000).

After P5 the corpus carries all **11** `CONTROL_CLASSES` (added
`future_effective`, `implicit_change`, `cross_reference`); those three are
exercised by dedicated tests, not folded into the aggregate above.

---

## 5. `register_diff` — CIP-003-8 → CIP-003-9

| | before (T4 original) | after (P4 re-run) |
|---|---:|---:|
| diff rows | 13 | **22** |
| substantive | 2 | **6** |
| cosmetic | 11 | 16 |
| Attachment-1 Section 6 | **false negative** | **resolved** (`PART_ADDED` ×4) |
| diff-false-negatives vs T4 ground truth | 1 | **0** |

Substantive set after P4: `RENUMBERED` 1.2.6→1.2.7 (shift-insert);
`LANGUAGE_CHANGED substantive` R1 1.2.6 (“Vendor electronic remote access
security controls” replaces “CIP Exceptional Circumstances”); **`PART_ADDED` × 4
— Attachment 1 Section 6 + 6.1–6.3** (vendor-remote-access program).

Original T4 figures are kept as a correction in
`portal_wiki/canonical/unit-compliance-change-pipeline.md`, not deleted.

---

## 6. Derived artifacts

- `nerc_cip_map.json` regenerated at P4 (**254 entries**); HEAD map tracks the
  255-node register.
- `applicability.gate_presentation()`: the `low` dimension is no longer
  disclaimed as un-gateable — CIP-003 Attachment 1 is in the register (§1.4).
- `fetch_pdfs` also pulls `_ARCHIVED_STANDARDS` (`cip-003-8`) so the T4 diff has
  its historical side.

---

## 7. §1.3 colon-lead-in signal — pre-fix table (the gate input)

Re-derived from `1d314ca0a^` (pre-P1 register): **6** R-level nodes whose verbatim
lead-in ends in `:` with **zero** extracted children — the exact rows Phase 0
required on the operator’s desk. Post-P1/P2 HEAD reports **0** such offenders
(`test_no_requirement_has_a_colon_lead_in_with_zero_children`).

| standard | req | lead-in ends | extracted parts (pre-P1) |
|---|---|---|---:|
| CIP-002-5.1a | R1 | *"…for purposes of parts 1.1 through 1.3:"* | 0 |
| CIP-002-5.1a | R2 | *"The Responsible Entity shall:"* | 0 |
| CIP-012-2 | R1 | *"The plan shall include:"* | 0 |
| CIP-013-2 | R1 | *"The plan(s) shall include:"* | 0 |
| CIP-014-3 | R4 | *"The evaluation shall consider the following:"* | 0 |
| CIP-014-3 | R5 | *"The physical security plan(s) shall include the following attributes:"* | 0 |

Pre-P1, all 14 standards reported `n_missing: 0` while four standards
(CIP-002/012/013/014) had `n_parts: 0` — the self-derived denominator (§1.1).

---

## 8. Acceptance cross-check at HEAD (re-read, not from this file’s prose)

| # | item | status at HEAD |
|---|---|---|
| 1 | `_PART_RE` three-level; CIP-003 special case deleted or reasoned | **hold** — `^\d+(?:\.\d+)+$`; `_CIP003_LEAF_RE` gone; `_cip003_r1_parts` kept with recorded reasons (leaves-only + impact enrichment) |
| 2 | fidelity vs completeness separate; `denominator_source` never `extractor` | **hold** — see §1 |
| 3 | no colon-lead-in with zero children (or recorded reason) | **hold** — 0 offenders at HEAD |
| 4 | CIP-002 R1 Parts 1.1–1.3 + Attachment 1 criteria addressable | **hold** — 23 criteria + 3 section nodes; R1 1.1–1.3 present |
| 5 | `nerc_cip_requirement()` answers `prose-cip-07` at Part granularity | **hold (offline)** — `parse_ref` + register hit-path resolves `CIP-002-5.1a Attachment 1 Part *` exactly; live MCP serve is orchestrator’s |
| 6 | completeness test can fail; degenerate-denominator guard | **hold** — `test_completeness_denominator_is_never_self_derived`, `test_no_standard_reports_a_completeness_hole` |
| 7 | coverage / planted / diff before→after | **hold** — this file §3–§5 |
| 8 | three missing control classes | **hold** — `10_future_effective.md`, `11_implicit_change.md`, `12_cross_reference.md` |
| 9 | `built_at` real + source set + extractor commit | **hold** — `2026-09-15T11:29:13+00:00`, 14 PDFs, `7b609736a8ba-dirty` |
| 10 | `[GATE]` on operator’s desk with §1.3 table | **hold** — `coding_task/FINDING_CIP_REGISTER_GATE_20261206.md` (§7 table attached there) |

---

## 9. How to re-verify (orchestrator)

```bash
# register shape + report split
uv run python - <<'PY'
import json
from pathlib import Path
d = json.loads(Path("portal/modules/compliance/data/nerc_cip_register.json").read_text())
er = d["extraction_report"]
print("nodes", len(d["nodes"]), "parts", er["n_parts"])
print("fidelity", er["fidelity"])
print("completeness", er["completeness"]["n_missing"], er["completeness"]["incomplete_standards"])
bad = [k for k,v in er["completeness"]["denominator_source_by_standard"].items() if "extractor" in v]
print("extractor denominators", bad)
PY

# tests that can actually fail
uv run pytest tests/unit/test_cip_register.py tests/unit/test_compliance_planted.py -q
```

**Works if:** `nodes ≥ 254`, `n_fidelity_failed == 0`, `n_missing == 0`,
`extractor denominators == []`, both suites green.
**Fails if:** any `denominator_source` contains `extractor`, fidelity has failures,
or a colon-lead-in offender reappears.
