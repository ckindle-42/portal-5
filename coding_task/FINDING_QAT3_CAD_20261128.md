# QAT #3 CAD failures — evidence boundary

Status: partial. The local QAT receipt and source were inspected. The row traces and timestamped pipeline, CAD MCP, and engine logs named in the brief are not present in this workspace, and no live services were queried. No product, scenario, sampling, or grader change is justified until those missing tool responses and logs are read.

## Run provenance

The local receipt is `results/qat/qat3-b08125684/results.jsonl`; its report is `results/qat/qat3-b08125684/QAT_REPORT.md`. The run records git SHA `b08125684abd8d50eabc5bffc36451cafff90fdc`, `portal.yaml` SHA `aee09107ef86d811505fba02e4f565faf5c9b052f8aa1008b554ae913cb9f29a`, and `backends.yaml` SHA `47e1510620bc9a7073d8c2e35f42783ea38e4dbc66d6f9a7c849d2c959614f11`. The current workspace has the same two config hashes, and the relevant QAT/CAD files are unchanged from the recorded run commit. The run directory contains only the report and JSONL receipt, not the per-row traces or screenshots.

## Row findings

### `s2-p1-auto-coding::cad`

- The receipt records `FAIL`, `INFRA_ENV_GAP`, served model `Qwen3-Coder-30B-A3B-Instruct-4bit`, `duration_s=600.5`, `slow_seat_s=600.5`, and `backend=""`.
- Its detail is: `turn truncated: stream error — the reply ended early: turn deadline exceeded after 300s]`.
- Tool telemetry is empty: zero calls, no failed calls, and no observed tools. This supports the recorded timeout classification, but it does not prove that host load caused it. The required contemporaneous pipeline/oMLX/Ollama logs are absent, so the environment-only stop condition cannot be established and no timeout or seat change is proposed.

### `s4-auto-coding-cad-core`

- The receipt records `FAIL`, `MODEL_QUALITY_GAP`, served model `Qwen3-Coder-30B-A3B-Instruct-4bit`, and `duration_s=16.343`.
- Its detail is: `degenerate line repetition loop in assistant response`.
- Telemetry lists five failed `kb_search` calls, `recall` and `sandbox_status` among observed tools, and `tool_call_count=2`. The answer itself is not present in the JSONL receipt. The current source constructs the core prompt generically as `Give your best complete answer for your specialisation ({pid}).` (`tests/qat/scenarios.py`, `_adaptive_scenario`). That broad prompt is a scenario/model interaction candidate, not a verified root cause. No sampling or prompt edit is made without the missing trace.

### `s5-cad-measurement-and-convert`

- The receipt records `FAIL`, `MODEL_QUALITY_GAP`, backend `omlx-coding`, and detail: `missing stl artifact payload; missing png artifact payload; no readable STL payload was downloaded; no valid CAD render PNG was downloaded; convert_cad produced no OBJ mesh payload`.
- Telemetry records failed calls to `cad_render`, `cad_build` three times, and `convert_cad`; the `cad_finalize` receipt is at stage `validate`. The detailed `cad_build`/`cad_render` error payloads are absent, so their root cause is unknown.
- The saved answer tail shows the same `with BuildPart() as bracket:` script repeated, although the CAD persona asks for algebra mode and explicitly says not to use `with BuildPart()`. The same tail records the converter error: `{"input_path": "/tmp/build123d_output.stl"}` — `{"error": "Input not found: build123d_output.stl"}`. This proves the attempted conversion path was not present; it does not explain the failed build/render calls.
- There is a scenario/tool contract ambiguity worth resolving: `tests/qat/uat_behavioral.py` says `target_format='obj'` and “the STL filename delivered above,” while the actual tool signature is `convert_cad(input_path, to_format)`. `cad_finalize` returns `stl_path` and `stl_url`; `_resolve_input` searches the supplied basename under CAD output/uploads, then tries the shared upload resolver. Passing `/tmp/build123d_output.stl` therefore does not read a host `/tmp` file and fails if no matching basename exists. This supports a prompt-clarity candidate, but the missing tool outputs prevent attributing the artifact failures solely to that ambiguity. The grader's payload checks were not changed.

## Required orchestrator evidence and reruns

After collecting the row timestamps and reading the timestamped pipeline, CAD MCP, and engine logs, run these commands from the active QAT worktree:

```bash
uv run --extra dev python -m tests.qat --scenario 's2-p1-auto-coding::cad'
uv run --extra dev python -m tests.qat --scenario 's4-auto-coding-cad-core'
uv run --extra dev python -m tests.qat --scenario 's5-cad-measurement-and-convert'
```

Evidence of recovery is a `PASS` for each targeted row. For S2, retain the served backend and deadline evidence and verify whether the host was quiet. For S4, inspect the answer and tool results for repeated lines and failed `kb_search` calls. For S5, require readable STL and PNG payloads, a valid OBJ payload from `convert_cad`, measured bounds `60 x 40 x 30`, and the converter's actual `input_path`/`to_format` values. A passing result alone does not establish the root cause; preserve the corresponding service log lines and tool responses.

## Gate output

```text
uv run pytest tests/unit/ -q
============ 1905 passed, 36 skipped, 1 warning in 77.75s (0:01:17) ============

uv run ruff check .
All checks passed!

uv run ruff format --check .
1386 files already formatted

uv run mypy portal/
Success: no issues found in 670 source files

python3 scripts/complexity_report.py --gate
[complexity] GATE OK — totals within the declared ceilings:
  data_lines: 10,171 <= 13,370 (headroom 3,199)
  god_lines: 65,905 <= 71,202 (headroom 5,297)
  unwired_scripts: 25 <= 25 (headroom 0)
  identical_pairs: 0 <= 0 (headroom 0)
  committed_blob_bytes: 1,792,894 <= 1,873,616 (headroom 80,722)
reported, not gated: prose 55,772 (baseline 60,282), god_funcs 571 (baseline 546)
```
