---
id: unit-known-limitations-omlx-qwen38-oq4e-mtp-runaway-reasoning
kind: what
title: oMLX Qwen3.8-27B-oQ4e-mtp runaway reasoning — auto-coding served by evaluated Ollama arm (MITIGATED)
sources:
- type: code
  path: config/backends.yaml
- type: code
  path: portal/platform/inference/router/validation.py
- type: code
  path: tests/unit/test_omlx_backend.py
- type: doc
  path: docs/findings/QWEN38_MTP_RUNAWAY_ROOT_20261127.md
claims:
- probe: repo.symbol.exists
  path: tests/unit/test_omlx_backend.py
  symbol: test_omlx_coding_outranks_ollama_coding
  equals: true
- probe: repo.symbol.exists
  path: tests/unit/test_omlx_backend.py
  symbol: test_parity_default_and_precedence
  equals: true
confidence: high
tags:
- known-limitations
- omlx
- routing
- qwen3.8

---

#### oMLX `Qwen3.8-27B-oQ4e-mtp` side-car — runaway reasoning on the auto-coding prompt (MITIGATED; other seats unaudited)

- **ID**: P5-OMLX-QWEN38-MTP-001
- **Status**: Mitigated for the auto-coding base seat by routing it to its evaluated Ollama GGUF. The oMLX prompt divergence has a per-model parity fix, but the oMLX arm has not been requalified on the seat's real-use workload.
- **Original live comparison** (2026-11-27, auto-coding prompt, seat sampling 1.0/0.95/20/0/presence 0, max_tokens 12000, no tools): Ollama GGUF finished with `stop`, 4,699 tokens, 29 reasoning lines, and a 17.6k-character answer. oMLX `Qwen3.8-27B-oQ4e-mtp` finished with `length` on 7/7 runs, returned empty content, and degraded reasoning; a 6-run presence-penalty 0.0 vs 1.5 comparison did not help. QAT `s4-auto-coding-core` through OWUI generated 8,346 then 31,312 tokens before the 900-second Pipeline cap.
- **Root cause and mitigation**: the checkpoint's chat template defaults unset `reasoning_effort` to `xhigh`, unlike Ollama's renderer (169 vs 131 prompt tokens). With `chat_template_kwargs.reasoning_effort=medium`, the same prompt finished 3/3, with 8,144 median tokens at 38 tok/s; raw `/v1/completions` with the byte-exact Ollama prompt finished 3/3 at 6,774 median tokens and 38 tok/s. Per-model `reasoning_effort_default: medium` now covers every declared Qwen3.8-27B checkpoint. This corrected the prompt divergence but did not change the prior auto-coding seat decision. Full analysis: `docs/findings/QWEN38_MTP_RUNAWAY_ROOT_20261127.md`.
- **Template audit (2026-11-27, `/Volumes/data01/omlx-models/*/chat_template.jinja`)**: only the Qwen3.8-27B* checkpoints carry the `xhigh` default — `Qwen3.8-27B-oQ4e-mtp`, `Qwen3.8-27B-4bit`, `Qwen3.8-27B-opencode-adapted`, `Qwen3.8-27B-pi-adapted`. Qwen3.5-9B-oQ4e-mtp, the gemma-4 and Nemotron conversions, Laguna, Tongyi, VulnLLM-R and the Inkling checkpoints do not (Inkling's `reasoning_effort` is a float knob, not a string tier — a blanket default in the request builder would break those seats, which is why the parity tier is per-model config).
- **Fix**: per-model `reasoning_effort_default: medium` in `config/backends.yaml` on every declared entry of an affected checkpoint (`Qwen3.8-27B-oQ4e-mtp` in `omlx-coding`, `omlx-general` and `omlx-reasoning`, the `:opencode`/`:pi` LoRA profiles, and `Qwen3.8-27B-4bit`). `portal/platform/inference/router/validation.py` `_inject_omlx_options` applies it at the lowest precedence: a caller top-level `reasoning_effort`, a caller-supplied `chat_template_kwargs` effort, an explicit caller `"none"`, and a seat-declared workspace `reasoning_effort` all win; models without the template default get nothing. No model names in Python.
- **Routing**: `auto-coding`'s base seat now resolves to `ollama-coding` and its evaluated `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` tag. The oMLX ctx96k alias was removed from `omlx-coding`; the bare-tag alias remains for `auto-coding::qwen38coder`. `general-fast`/`general-deep` (through their `auto-daily` aliases) and `auto-compliance` keep their existing routes.
- **Other unaudited aliases** to this oMLX side-car: `auto-daily::deep` (`general-deep`), `auto-coding::qwen38coder`, `auto-reasoning::deep`, `compliance-mapping::qwen38`, `compliance-council-qwen38`, and `bench-qwen38-cad`. `auto-coding::heavy` and `auto-spl` address the same oMLX model directly and are also unaudited for this prompt failure. `auto-compliance` remains unchanged and has prior live proof on this model.
- **Guarded by**: `test_omlx_coding_outranks_ollama_coding` and `test_parity_default_and_precedence` in `tests/unit/test_omlx_backend.py`.

## Why

The 2026-11-27 run exposed two separate decisions: the oMLX side-car's runaway was caused by the template's implicit `xhigh` effort, while the auto-coding seat was actually won by the Ollama GGUF on real-use work. The per-model `medium` default fixes the prompt divergence, but the 3/3 same-prompt completion probe does not replace a seat evaluation. `auto-coding` therefore stays on the evaluated GGUF; the remaining aliases stay in place for their current workspaces and remain unaudited for this failure mode unless listed as live-proven above.
