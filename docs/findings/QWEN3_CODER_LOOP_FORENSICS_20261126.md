# Qwen3-Coder loop forensics — 2026-11-26

## Finding

The available records do not establish that the 11/18–11/21 `finish_reason=length` increase was a decoding loop. Those completions were all capped at 24 or 128 output tokens; the 10/29–10/31 comparison workload was capped at 16,384. A length finish at 24/128 is an output-budget result, not proof of repetition. The 11/26 08:20 completion did exhaust an 8,192-token cap, but its generated text is not in the logs, so repetition itself cannot be checked.

Prefix-cache state is the strongest engine-side lead for the *same-body/different-outcome* report. The Qwen3-Coder model's saved settings have cache enabled around the reported turns, logs record paged restores near the four 41-token stop results, and an upstream oMLX issue reports Qwen3-Coder cache-hit output divergence on 0.7.2, 0.7.3, and 0.8.2. That upstream reproduction used a 5-bit model at temperature 0 with frozen prompts; this host uses a 4-bit model with different, unlogged request parameters. It is evidence for a plausible mechanism, not proof that cache reuse caused this incident.

The cache was already enabled before the baseline, so no newly enabled cache switch explains the onset. The release of oMLX 0.8.0 on 11/18 aligns with the spike, but retained local logs do not prove which oMLX version served on that date. No local template or BigFix sampling defect is proven, and no fix is made.

## Completion counts and workload caps

Counts below are unique completion records. Raw concatenation of both oMLX log sinks duplicates one 11/19 record and six 11/20 records; the corrected request totals agree with `~/.omlx/usage.sqlite3`'s hourly usage table. `length` counts are from the completion records. `finish_reason=length` is a hard output cap and does not by itself establish a loop.

| Local date | Unique completions / `length` | Request cap(s) | Notes and source anchors |
| --- | ---: | --- | --- |
| 10/29 | 159 / 0 | 16,384 | All records at 16,384; `/opt/homebrew/var/log/omlx.log:421182–425579` |
| 10/30 | 215 / 1 | 16,384 | The one length output is 16,384 tokens; `/opt/homebrew/var/log/omlx.log:425610–434230`, length at `:425718` |
| 10/31 | 120 / 0 | 16,384 | `/opt/homebrew/var/log/omlx.log:434508–436405` |
| 11/18 | 18 / 9 | 24 | 9 length, 8 stop, 1 tool call; every request capped at 24. Length records span `/opt/homebrew/var/log/omlx.log:525669–526755` |
| 11/19 | 1 / 1 | 24 | One completion appears in both sinks (`server.log.2026-11-19:1243`; `omlx.log:529177`) |
| 11/20 | 42 / 19 | 128 | 19 length, 18 stop, 5 tool calls. Raw sink rows are 48 because six completions are duplicated; unique records are in `server.log.2026-11-20:1033–15093` and `omlx.log:542201–543734` |
| 11/21 | 17 / 11 | 128 | 11 length, 3 stop, 3 tool calls; length records at `server.log.2026-11-21:19509–19519` and later entries through `:54795` |
| 11/22 | 87 / 3 | 8,192 (29); 16,384 (58) | Lengths all at 8,192; `server.log.2026-11-22:2665, 6018, 8073` |
| 11/23 | 35 / 1 | 8,192 (10); 16,384 (25) | The length completion is at 8,192; `server.log.2026-11-23:632` |
| 11/24 | 126 / 2 | 16,384 | Both length completions at 16,384; `server.log.2026-11-24:5166, 6674` |
| 11/25 | 18 / 0 | 8,192 (6); 16,384 (12) | `server.log.2026-11-25` |
| 11/26* | 87 / 2 | 8,192 (15); 16,384 (72) | Through 08:29 local; length completions at `server.log:681, 7584` |

The 11/18–11/21 spike is 40/78 unique completions at 24/128 output-token caps. The 11/22–11/26 period is 8/353, but its cap mix changed: 6/60 at 8,192 and 2/293 at 16,384. That distribution explains much of the aggregate rate drop without showing that a decoder or cache defect was fixed. It also changes task mix and is not a matched before/after comparison.

## Engine and cache timeline

| Date | Evidence | Interpretation |
| --- | --- | --- |
| 10/21 | Retained oMLX startup log identifies Homebrew oMLX 0.7.2 at `/opt/homebrew/var/log/omlx.log:400553`. The 10/21 settings snapshot has cache enabled, `hot_cache_only=false`, SSD cache size `auto`, and hot cache size 0 (`~/.omlx/settings.json.autoupdate-20261021T221209Z:54–66`). | Paged-prefix caching predates the baseline and spike. The Oct 21 model-settings snapshot has no Qwen3-Coder entry, so it does not establish that model's then-effective sampler or feature overrides. |
| 10/28–10/31 | `source=paged` cache-restore events are present in the OMLX logs (654 on 10/29, 1,024 on 10/30, and 1,219 on 10/31). | The baseline already included cache hits. |
| 11/05 | `~/omlx-live/venv.backup-073` contains oMLX 0.7.3 package metadata, born 11/05. | A 0.7.3 environment existed; this does not prove it was the serving environment on each date. |
| 11/18 | oMLX 0.8.0 release date. The first large length-count spike is in the same day's logs. | Temporal alignment only. The retained OMLX server logs do not record an active 0.8.x version marker for 11/18. |
| 11/20–11/21 | Model snapshots retain the same Qwen3-Coder sampling and feature values. Global cache remains enabled, paged SSD allowed. | No saved setting change accounts for the high length counts. |
| 11/22 | oMLX 0.8.2 release; issue #2775 was re-tested the same day with the Qwen3-Coder 5-bit model and still reported cache-hit output divergence. | The issue is still relevant to 0.8.2, but does not prove the 4-bit host is affected. |
| 11/24 | Current `~/omlx-live/venv` package metadata is oMLX 0.8.3, installed 11/24 11:07 CST. Release notes describe Inkling 2 and Hy4 changes, including a Hy4-specific SSD block-size/cache fix; they do not name Qwen3-Coder. | 0.8.3 is installed now. The changelog does not document a Qwen3-Coder cache fix. |
| 11/26 | Four reported 41-token stop completions are at `server.log:673, 2045, 3006, 5526`; paged-restore messages immediately precede each at `:670, 2042, 3003, 5523`. The reported 08:20 length completion (8,192 tokens) is at `:7584`; a paged restore is at `:7549`, about 2m17s earlier. | The first four are tightly time-correlated with paged restores. The 08:20 restore is only time-correlated: logs have no request ID linking it to that completion. |

Ollama startup logs show 0.40.16 on 11/17 15:34 (`ollama.log.2.gz:837112`), 0.40.17 on 11/22 20:35 (`ollama.log:54834`), and 0.40.18 on 11/24 11:00 (`ollama.log:461476`). The Qwen3-Coder-4bit completion records examined here are in oMLX logs. These Ollama changes therefore do not explain those recorded completions; the logs do not establish whether a different unrecorded turn fell back to Ollama.

## Speculation, KV quantization, cache settings

The Qwen3-Coder entry in `~/.omlx/model_settings.json` and saved snapshots 11/06, 11/20, 11/21, and 11/24 all show `specprefill_enabled=false`, `dflash_enabled=false`, `mtp_enabled=false`, and `turboquant_kv_enabled=false`. Its sampling remains temperature 0.7, top-p 0.8, top-k 20, repetition penalty 1.05, `force_sampling=false` (for example `model_settings.json.autoupdate-20261106T014021Z:186–225`, `...20261120T103704Z:517–557`, and current `model_settings.json:529–570`). The five saved `model_settings.json.dflash-ab-*` files show the same Qwen feature flags false.

The 10/21 model-settings snapshot has no Qwen3-Coder entry, and there is no model-settings snapshot from 10/29–10/31. Therefore current feature flags are verified off, but their exact values on the baseline dates are not established. Global cache is explicitly enabled with `hot_cache_only=false`; the SSD cache size changes from `auto` in the 10/21 snapshot to `64GB` by 11/06. Paged cache restores are present before, during, and after the spike.

## Template and tool path

The installed 4-bit model has `chat_template.jinja`; its `tokenizer_config.json` has no `chat_template` or `tool_parser_type` entry. The local template is 6,722 bytes, SHA-256 `672e747c77e990320152343b0a4951222e40de5645297905d89afba05586d827`. The pinned upstream [Qwen3-Coder template](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct/blob/573fa3901e5799703b1e60825b0ec024a4c0f1d3/chat_template.jinja) is 6,211 bytes, SHA-256 `5a38bfa05833266240066aedc497decc9b00cc0d3e3b8cceea98cf530196ab06`.

The templates differ in schema serialization: the local one formats enum/required lists with its `render_item_list` macro; upstream uses `render_extra_keys`, adds a `# Tools` heading, and serializes nested or extra schema fields more generally. Both use the same Qwen XML tool-call envelope (`<tool_call>`, `<function=...>`, `<parameter=...>`). The schema-rendering difference is real, but no failing schema or vendor rule proves the local template wrong, so no template replacement is justified.

The installed MLX-LM parser is `mlx_lm.tool_parsers.qwen3_coder.parse_tool_call`, which extracts the XML `<function>` and `<parameter>` form (`mlx_lm/tool_parsers/qwen3_coder.py:94–131`). oMLX's chat path supplies resolved tools to `tokenizer.apply_chat_template` (`omlx/server.py:5154–5175, 6319–6338`). Portal's streaming request builder resolves and filters the workspace tool pool, converts registry schemas with `tool_registry.get_openai_tools`, then sends those schemas and `tool_choice` to the backend (`portal/platform/inference/router/streaming.py:2951–3077`). The backend template, not Portal, renders those OpenAI schemas into Qwen's XML prompt format. The model-server logs contain `finish_reason=tool_calls` outcomes, confirming parsed calls occurred, but they do not log whether tools were offered for each request. A tool-bearing-turn cluster cannot be computed.

The BigFix persona has been pinned to Qwen3-Coder with temperature 0.7, top-p 0.8, top-k 20, min-p 0.05, repetition penalty 1.05, and three tools since the 10/20 config commit (`config/portal.yaml:1673–1698`; blame points to `4574ba310`). The 11/04 config change set `think:null` and `presence_penalty:null` for this variant, preserving its pre-existing behavior after the base `auto-coding` seat moved to Qwen3.8 (`d5732c167`). The 11/26 `bigfix-loop` commit `54a69b6c8` changes BigFix `tool_choice` from required to optional and makes explicit tool selection intent-driven. This affects tool use, not sampler values; first repeated-stop example is before that commit, and whether the 08:20 live server loaded it is unknown. The sibling lane already landed this change, so it is not duplicated here.

## Sampling actually applied

In oMLX 0.8.3 `get_sampling_params`, ordinary sampling knobs resolve request > per-model > OCR > global unless `force_sampling` is enabled; repetition penalty separately resolves request > model > OCR > global (`~/omlx-live/venv/lib/python3.13/site-packages/omlx/server.py:1898–1981`). With this model's `force_sampling=false`, a request-level `top_k` or repetition penalty overrides the saved 20 / 1.05. The saved per-model values are honored only when the request omits them. The request bodies are not logged, so the exact effective sampler for any completion cannot be recovered here. The sibling sampling lane owns the pipeline-on-wire question.

## Orchestrator A/B after QAT

**Body blocker:** neither the provided brief nor the retained logs contain the exact OpenAI JSON body for the 981-token BigFix request. Logs have no message text, prompt-token count, tools-present flag, or request ID. Do not reconstruct a plausible body from the persona description. Before running, recover the original request JSON from its source and save it byte-for-byte as `$HOME/coding_task/scratch/qwen3-coder-bigfix-981.json`; verify its provenance and 981-token prompt with the same tokenizer. Without that source, the required exact-body A/B is blocked.

Once that exact body exists and QAT plus any other inference are idle, use the admin API to run 20 sequential requests with cache off, then 20 with cache on. This leaves the model, installed engine, template, and full request body fixed. The settings endpoint is `POST /admin/api/global-settings` and accepts `cache_enabled`; the cache clear endpoints require admin authentication. The live admin key must be supplied through the environment and must not be written into the body or logs. Example shell sequence (the first `test` intentionally fails until the original body is recovered):

```bash
set -eu
QWEN_CODER_BODY="$HOME/coding_task/scratch/qwen3-coder-bigfix-981.json"
OMLX_BASE_URL="http://127.0.0.1:8085"
OMLX_ADMIN_KEY="${OMLX_ADMIN_KEY:?export the local oMLX admin API key first}"
OMLX_LOG="$HOME/.omlx/logs/server.log"
test -s "$QWEN_CODER_BODY"
jq -e '.messages | type == "array"' "$QWEN_CODER_BODY" >/dev/null

admin() {
  curl --fail --silent --show-error \
    -H "Authorization: Bearer $OMLX_ADMIN_KEY" \
    -H 'Content-Type: application/json' "$@"
}
replay20() {
  for n in $(seq 1 20); do
    curl --fail --silent --show-error --no-buffer -o /dev/null \
      -H "Authorization: Bearer $OMLX_ADMIN_KEY" \
      -H 'Content-Type: application/json' \
      --data-binary "@$QWEN_CODER_BODY" \
      "$OMLX_BASE_URL/v1/chat/completions"
  done
}
show_log_delta() {
  first_line="$1"; last_line="$2"
  python3 - "$OMLX_LOG" "$first_line" "$last_line" <<'PY'
import re, sys
path, first, last = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
for number, line in enumerate(open(path, errors="ignore"), 1):
    if not first <= number <= last or "Chat completion" not in line or "Qwen3-Coder-30B-A3B-Instruct-4bit" not in line:
        continue
    stamp = re.search(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d", line)
    tokens = re.search(r"\b([0-9,]+) tokens\b", line)
    reason = re.search(r"finish_reason=([^\s,]+)", line)
    cap = re.search(r"request_max_tokens=([^\s,]+)", line)
    print(stamp.group(0) if stamp else "?", tokens.group(1) if tokens else "?",
          reason.group(1) if reason else "?", cap.group(1) if cap else "?")
PY
}

prior_cache_state="$(admin "$OMLX_BASE_URL/admin/api/global-settings" | jq -r '.cache.enabled')"
restore_cache() {
  admin -X POST --data "{\"cache_enabled\":$prior_cache_state}" \
    "$OMLX_BASE_URL/admin/api/global-settings" >/dev/null
}
trap restore_cache EXIT
line_before="$(wc -l < "$OMLX_LOG" | tr -d ' ')"
admin -X POST --data '{"cache_enabled":false}' "$OMLX_BASE_URL/admin/api/global-settings" >/dev/null
replay20
line_after="$(wc -l < "$OMLX_LOG" | tr -d ' ')"
printf 'cache_off lines %s-%s\n' "$((line_before + 1))" "$line_after"
show_log_delta "$((line_before + 1))" "$line_after"

admin -X POST --data '{"cache_enabled":true}' "$OMLX_BASE_URL/admin/api/global-settings" >/dev/null
admin -X POST "$OMLX_BASE_URL/admin/api/hot-cache/clear" >/dev/null
admin -X POST "$OMLX_BASE_URL/admin/api/ssd-cache/clear" >/dev/null
line_before="$(wc -l < "$OMLX_LOG" | tr -d ' ')"
replay20
line_after="$(wc -l < "$OMLX_LOG" | tr -d ' ')"
printf 'cache_on lines %s-%s\n' "$((line_before + 1))" "$line_after"
show_log_delta "$((line_before + 1))" "$line_after"

restore_cache
trap - EXIT
```

Read exactly 20 metadata rows per arm with `tokens`, `finish_reason`, and requested cap; confirm cache-off produces no paged restore and that cache-on requests after the cold first request do restore cache. A meaningful cache signal is a substantially higher 8,192-token `length` rate in the cache-on arm together with paged restores. Similar rates, or length events without paged restores in the on arm, weaken this hypothesis. The settings endpoint is global: run only after QAT and other inference are idle, and verify the original cache-enabled state is restored. Because the original body is missing, this sequence is a handoff template, not a completed live experiment.

## Limits and sources

- No inference calls were made. Logs and settings are read-only evidence; no live server state was changed.
- The logs do not include generated text, so repetition/n-gram loops cannot be measured; `finish_reason=length` is not a loop label.
- The logs do not record exact request JSON, input tokens, tool availability, or a request ID. The reported 981-token body cannot be reproduced from them.
- The loaded tokenizer's actual parser instance was not inspected; its selection is inferred from the installed template, parser implementation, and oMLX code path.
- Installed 0.8.3 package and a 0.7.3 backup are known, but the serving oMLX version on 11/18 is not. The retained `/opt/homebrew` OMLX log identifies 0.7.2 on 10/21; later 0.8.x startup identity is not present in the examined logs.
- Qwen3-Coder cache-hit divergence evidence from upstream uses 5-bit weights and temperature 0, while this host is 4-bit and logged request sampling is unavailable.
- No available wiki fact-unit tool was present in this worker session; code/config claims were checked directly against current files and HEAD.

Sources: [oMLX issue #2775](https://github.com/jundot/omlx/issues/2775) (reports cache-hit output divergence for Qwen3-Coder 5-bit through oMLX 0.8.2); [oMLX releases](https://github.com/jundot/omlx/releases) (0.8.0 released 11/18; 0.8.3 notes); [pinned upstream Qwen3-Coder template](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct/blob/573fa3901e5799703b1e60825b0ec024a4c0f1d3/chat_template.jinja).
