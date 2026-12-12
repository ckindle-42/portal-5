# Compliance established defects: W02 estimator mismatch and A01/A02 document selection

Fixes for the two non-reasoning defects identified in `docs/research/COMPLIANCE_MISSES_ROOT_CAUSE_20261212.md`:
1. **W02** (`CIP-007-6 R5`): direct-read fit estimator mismatch against the Pipeline's enforced `context_budget`.
2. **A01 / A02** (`CIP-003-9 R1 Part 1.1` / `Part 1.2`): cross-family document selection omission in `requirement_reader.select_documents`.

---

## 1. W02 — Direct-read fit estimator mismatch

### Root cause
`portal/modules/compliance/core/requirement_reader.py` previously priced the direct packet with a hardcoded `_DIRECT_BYTES_PER_TOKEN = 4.0`, counting only `direct_user` UTF-8 bytes and subtracting `sweep._TEMPLATE_RESERVE` (`512`) inside `window_fit()`. Meanwhile, the Pipeline's enforced guard in `portal/platform/inference/router/context_budget.py` (`fit_prompt`) prices all `messages` (`system` + `user` + `_PER_MESSAGE_TOKENS * len(messages)`) using engine-aware `_CHARS_PER_TOKEN` (`{"ollama": 3.0, "omlx": 3.5}`) against `_prompt_budget(body, limit)` (`limit - min(max_tokens, limit // 4)`).

On W02 (`CIP-007-6 R5`, 20 selected documents, `473,397` chars in `direct_user`):
- **Old decision (`requirement_reader.py` at `4.0` bytes/token):** `118,914` estimated tokens vs. `126,464` available (`131,072 - 4,096 - 512`) → `fits = True`, so `_read_direct` sent the 473K-char prompt, which `context_budget.fit_prompt` (`omlx` at `3.5`) estimated at `135,392 > 126,976` and refused (`direct_refused="context"`), forcing fallback to `_read_extract`.
- **New decision (`context_budget.check_prompt_fit` with `engine="omlx"`):** `estimated_tokens = 135,392` vs. `budget = 126,976` (`131,072 - 4,096`) → `fits = False`, agreeing with the Pipeline's enforced budget and routing directly to `_read_extract` without a doomed 135K-token direct attempt.

### Fix
- `portal/platform/inference/model_addressing.py`: added `workspace_engine(workspace_id)` resolving the primary backend engine (`omlx` or `ollama`, descending `priority`) from `config/backends.yaml` `workspace_routing` and `backends`.
- `portal/platform/inference/router/context_budget.py`: added `check_prompt_fit(body, *, workspace_id, model, engine)` using `context_window`, `estimate_tokens`, and `_prompt_budget` (single source of truth matching `fit_prompt` without mutating `body`).
- `portal/modules/compliance/core/requirement_reader.py`: removed `_DIRECT_BYTES_PER_TOKEN`, `_answer_context_limit()`, and `window_fit` usage; added `_answer_engine()` (respecting `COMPLIANCE_TRANSPORT=ollama-native` or `workspace_engine("compliance-mapping")`) and routed both `read_curated_requirement` and `_read_extract` token accounting through `check_prompt_fit` / `estimate_tokens`.

---

## 2. A01 / A02 — Cross-family document selection

### Root cause
`_selected_ids(repo, ref)` in `portal/modules/compliance/core/requirement_reader.py` extracted only the single `CIP-\d{3}` prefix from `ref` (`CIP-003` for both `A01` and `A02`) and matched `document_scope.standards_json` against that family (plus `"Cyber Security Policy" in logical_id`).
- For **A02** (`CIP-003-9 R1 Part 1.2`), the standard node's `verbatim_text` explicitly references `CIP-002` (`"For its assets identified in CIP-002 containing low impact BES Cyber Systems, if any:"`), and the question asks what the categorization procedure establishes about associated Cyber Assets. `CIP-002/BES Cyber System Categorization Process V9.pdf` (`document_scope` = `['CIP-002']`) was omitted, leaving 9 docs (`218K` chars) instead of 10.
- For **A01** (`CIP-003-9 R1 Part 1.1`), the question asks about classification `"under the LSPG categorization process"`, which refers to `CIP-002/BES Cyber System Categorization Process V9.pdf` (`title` = `"BES Cyber System Categorization Process"`), even though `CIP-003-9 R1 Part 1.1` does not name `CIP-002`.

### Fix
Updated `_selected_ids` and `select_documents` in `portal/modules/compliance/core/requirement_reader.py` (with no per-question rules or hardcoded ID/keyword lists):
1. **Standard & question family references:** extract all `\bCIP-\d{3}\b` prefixes from `ref`, `standard_text` (`lead_in_text`, `verbatim_text`, `applicable_systems`), and `question`.
2. **IDF-scored document-title relevance:** `_question_matched_ids(repo, current, question)` scores token overlap between `question` and current `source_documents.title` (falling back to filename stem when `title` is absent or `>= 120` chars) by inverse document frequency (`sum(1 / df[w]) >= 1.2` or a corpus-unique `>= 12`-char term).

Validated read-only against `gap_store_ro_copy.db` and `use_case_eval_overlaid.jsonl`:
- **A01** (`CIP-003-9 R1 Part 1.1`): `9` → `10` docs (adds `CIP-002/BES Cyber System Categorization Process V9.pdf`), `estimated_tokens = 68,738 / 126,976` (`fits = True`).
- **A02** (`CIP-003-9 R1 Part 1.2`): `9` → `10` docs (adds `CIP-002/BES Cyber System Categorization Process V9.pdf`), `estimated_tokens = 68,753 / 126,976` (`fits = True`).
- **W05** (`CIP-010-4 R3`): `15` → `16` docs (adds `CIP-005/LSPG ESP and CIP Security Zone Commissioning Procedure v6.pdf`), `estimated_tokens = 108,217 / 126,976` (`fits = True`).

---

## 3. Live check for the orchestrator

Run `compliance_ask(..., store=False)` via the compliance MCP against the live store for **A01**, **A02**, **W02** (and the remaining 27 rows of `use_case_eval_overlaid.jsonl` for regression):

```python
compliance_ask(question=row["request"], ref=row["ref"], store=False)
```

**Receipt fields that prove it:**
- **A01** (`CIP-003-9 R1 Part 1.1`): `selected_documents` includes `CIP-002/BES Cyber System Categorization Process V9.pdf`; `read_mode == "direct"`; `call_receipts[0]["estimated_prompt_tokens"] == 68738`.
- **A02** (`CIP-003-9 R1 Part 1.2`): `selected_documents` includes `CIP-002/BES Cyber System Categorization Process V9.pdf`; `read_mode == "direct"`; `call_receipts[0]["estimated_prompt_tokens"] == 68753`; answer cites `BES Cyber System Categorization Process V9.pdf` instead of reporting it missing.
- **W02** (`CIP-007-6 R5`): `read_mode == "extract"` with **no** `direct_refused` field on any receipt (`call_receipts` starts directly at `stage == "extract"` because `check_prompt_fit` returned `fits=False` with `estimated_tokens=135392 > budget=126976`).
