# Security Judge Runaway Diagnosis (Arm 2, c01–c10)

Date: 2026-12-12  
Scope: Static code trace (`scripts/trials/sec_judgement_isolation.py`, `config/portal.yaml`, `config/backends.yaml`, `portal/platform/inference/router/validation.py`, `non_streaming.py`, `thinking.py`) and receipt comparison across `/Users/chris/projects/portal-5-secjudge-arm2/coding_task/scratch/builder_review_ledger_20261212/{answer,build}_c01..c10.json`.

## 1. Inference and Request Path Facts

- **Workspace & model**: `DEFAULT_MODEL = "security-investigator"` (`scripts/trials/sec_judgement_isolation.py:32`, `3989`), which routes to `Qwen4-35B-A3B-oQ4e-mtp` on oMLX (`config/portal.yaml:2997-3002`, `config/backends.yaml:927-941`; Ollama fallback `qwen4:35b-a3b-q4_K_M-ctx128k` at `config/backends.yaml:355`).
- **Thinking & effort**: `emits_reasoning: true` and `reasoning_effort: high` (`config/portal.yaml:3009-3010`; `config/backends.yaml:940-941`). Because `_answer_one` sends no `reasoning_effort`, `_inject_omlx_options` (`portal/platform/inference/router/validation.py:726-732`) injects `chat_template_kwargs.reasoning_effort = "high"`.
- **Output limit & sampling**: `predict_limit: 32768` (`config/portal.yaml:3004`, `config/backends.yaml:935`) is injected as `max_tokens = 32768` (`validation.py:720-721`). No `thinking_budget` reserve is applied (`_apply_bite_thinking_budget` at `validation.py:354-373` only runs when `portal_bite_tools` is present). Meanwhile, `_answer_one` (`scripts/trials/sec_judgement_isolation.py:3274`) sends `"temperature": 0`, overriding the workspace's card thinking-arm `temperature: 1.0` (`config/portal.yaml:3005`, `config/backends.yaml:926,936`), while `top_p=0.95`, `top_k=20`, `min_p=0.0` still apply from `portal.yaml`.
- **Structured output**: `_answer_one` (`scripts/trials/sec_judgement_isolation.py:3271-3276`) sends only `model`, `stream`, `temperature`, and `messages` — **no `response_format` (`json_schema` or `json_object`)**. The Pipeline and both engines support it: oMLX loads `Qwen4-35B-A3B-oQ4e-mtp` with `xgrammar` (`config/backends.yaml:923-924`) and `supports_native_response_format = True`, Ollama maps `response_format` in `portal/platform/inference/ollama_native.py:220`, and `portal/modules/security/core/review/model_client.py:254-257` already uses `response_format: {"type": "json_schema", ...}` on the Pipeline.
- **Prompt placement**: `_prompt` (`scripts/trials/sec_judgement_isolation.py:3093-3128`) places `"Return one JSON object with this shape: ..."` at the top of a single user message, followed by `Question ledger: ...` and `Rows: ...` (up to ~64k tokens), with no system message and no trailing format reminder.
- **Where reasoning & `finish_reason` were dropped**: `non_streaming.py:520-547` normalizes `<think>` into `msg["reasoning_content"]` and replaces empty `finish_reason == "length"` content with `TOKEN_LIMIT_NOTICE` (`portal/platform/inference/router/thinking.py:14`), returning `finish_reason` and `reasoning_content` in the `/v1/chat/completions` JSON. `sec_judgement_isolation.py:_answer_one` (`3287-3309` before this change) only read `message.get("content")` and discarded `choice.get("finish_reason")` and `message.get("reasoning_content")`.

## 2. Failure vs. Success Comparison (Arm 2, c01–c10)

| Case | Verdict | `parse_error` | Prompt tok | Reasoning tok | Visible tok | Total comp tok | Wall (s) | Rows | Truncated | Ledger (`present`/`omitted`/`unavail`) |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| c01 | malicious | No | 63,081 | 20,036 | 4,286 | 24,322 | 1,113.9 | 140 | True | 2 / 3 / 8 |
| c02 | malicious | No | 63,843 | 4,722 | 2,178 | 6,900 | 201.8 | 318 | True | 4 / 5 / 6 |
| c03 | malicious | No | 63,849 | 1,970 | 1,179 | 3,149 | 90.9 | 510 | True | 5 / 4 / 3 |
| c04 | insufficient | No | 63,790 | 1,403 | 2,144 | 3,547 | 186.9 | 220 | True | 2 / 3 / 10 |
| c05 | malicious | No | 7,399 | 13,359 | 2,407 | 15,766 | 598.3 | 35 | False | 7 / 0 / 4 |
| **c06** | **None** | **Yes** | **59,770** | **16,882** | **1,630** | **18,512** | **632.4** | **410** | **False** | **3 / 1 / 3** |
| c07 | malicious | No | 63,914 | 1,305 | 1,641 | 2,946 | 201.2 | 231 | True | 3 / 3 / 8 |
| c08 | insufficient | No | 63,995 | 5,199 | 1,528 | 6,727 | 309.1 | 372 | True | 3 / 3 / 8 |
| c09 | malicious | No | 63,934 | 3,614 | 1,720 | 5,334 | 274.0 | 305 | True | 11 / 5 / 5 |
| **c10** | **None** | **Yes** | **24,252** | **32,768** | **0** | **32,768** | **641.2** | **146** | **False** | **5 / 1 / 9** |

Observations from the receipts:
- **c06** did not hit the token limit (`18,512 / 32,768`). Its `raw_content` began with `# Verdict Analysis\n\n## Reasoning\n\n...` (~1,500 chars of markdown prose) followed by a valid ```` ```json ... ``` ```` block. `_parse_content` (`sec_judgement_isolation.py:3240-3248`) only strips a leading ```` ``` ```` fence (which saved `c07`), so it failed with `Expecting value: line 1 column 1 (char 0)`.
- **c10** spent the entire `32,768`-token output allowance in reasoning (`reasoning_tokens = 32,768`, `visible = 0`), hit `finish_reason='length'`, and received `TOKEN_LIMIT_NOTICE` from `non_streaming.py:529-535`.
- **Prompt/pack/ledger size is not the driver**: `c10` (`24,252` prompt tokens, `146` rows, `trunc=False`) and `c05` (`7,399` prompt tokens, `35` rows, `trunc=False`) had two of the three highest reasoning-token counts, whereas `c02/c03/c04/c07/c08/c09` (`~63,800–64,000` prompt tokens) finished in `1,305–5,199` reasoning tokens.

## 3. Causes Ranked by Evidence

1. **Unbounded `reasoning_effort: high` without a thinking-token reserve (plus `temperature: 0` override)** — *Primary cause of `c10` and the `13k–20k` reasoning spikes on `c01`, `c05`, `c06`.*  
   `security-investigator` runs with `reasoning_effort: high` and `max_tokens: 32768` with no `thinking_budget` reserve (`config/portal.yaml:3004,3009`, `validation.py:720-732`), while `_answer_one` forces `temperature: 0` against a thinking model tuned for `temperature: 1.0`. Once the model enters a protracted verification loop, nothing stops `<think>` before all `32,768` tokens are exhausted.
2. **Missing structured-output enforcement (`response_format`)** — *Primary cause of `c06` (and `c07`'s markdown fence).*  
   `_answer_one` sends no `response_format` (`sec_judgement_isolation.py:3271-3276`), leaving the model free to emit markdown headings (`# Verdict Analysis`) or code fences after `<think>` even though oMLX (`xgrammar`) and Ollama both support `response_format` on this workspace.
3. **Top-only JSON instruction placement** — *Secondary contributor to `c06`/`c07` format drift.*  
   The JSON shape instruction sits before up to ~64k tokens of `Question ledger:` and `Rows:` JSON (`_prompt`, `sec_judgement_isolation.py:3120-3128`), with no trailing reminder.

## 4. Recommended Single Change & Confirming Live Check

- **Recommended single change**: Set `"reasoning_effort": "medium"` on the judge request in `_answer_one` (`scripts/trials/sec_judgement_isolation.py:3271-3276`) — or equivalently on `security-investigator` if scoped to this harness first. Via `validation.py:381,403-425,722-725`, `"reasoning_effort": "medium"` sets `chat_template_kwargs.reasoning_effort = "medium"` and bounds `max_tokens = 16384`, directly curbing reasoning runaway without raising limits, adding retries, or loosening the parser. (If markdown preambles like `c06` still occur after `reasoning_effort: "medium"`, the next orthogonal step is adding `response_format: {"type": "json_schema", ...}`.)
- **Single live check**: Re-run `scripts/trials/sec_judgement_isolation.py answer` against the existing `build_c06.json`, `build_c10.json`, and `build_c01.json` packs with `"reasoning_effort": "medium"` (after the harness change in this commit so `finish_reason` and `reasoning_content` are persisted).
- **Pass criterion**: All three cases (`c01`, `c06`, `c10`) complete with `parse_error == null`, `finish_reason == "stop"`, `answer.verdict` populated (non-null), and `usage.completion_tokens_details.reasoning_tokens < 16384`.
