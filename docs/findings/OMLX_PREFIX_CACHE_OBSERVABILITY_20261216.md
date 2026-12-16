# oMLX prefix-cache observability (2026-12-16)

Installed engine: oMLX **0.8.5** (`omlx/_version.py`), process pid 9658, `python -m omlx.cli serve` from `/Users/chris/omlx-live/venv` via `~/Library/LaunchAgents/com.portal5.omlx.plist`. Config `~/.omlx/settings.json`: `cache.enabled` true, `cache.ssd_cache_max_size` `64GB`, `cache.hot_cache_max_size` `0` (hot tier off), `server.log_level` `info`. No config change is required to see per-request reuse. `GET /metrics` and `GET /v1/metrics` return 404.

The per-request counter is already on. It is the restored prefix length, after reconstruction and the exact-hit trim, not a count of lookups or of blocks written.

## Per request

**Completion usage (on).** A chat completion with `stream_options.include_usage: true` ends with `usage.prompt_tokens_details.cached_tokens`. oMLX sets that from `last_output.cached_tokens` (`omlx/server.py` stream log block, the `Usage(...)` built just after the `Chat completion:` log). The scheduler copies it as `max(0, request.cached_tokens - request.prefill_resumed_tokens)` (`omlx/scheduler.py`, the `RequestOutput(...)` in the step loop). `request.cached_tokens` is the block-table length after a successful paged restore (`request.cached_tokens = block_table.num_tokens`), then possibly minus one when an exact hit is trimmed to N-1 for the first decode token. `prefill_resumed_tokens` is locally computed KV kept across a pause, so a retry does not count those tokens as a hit. A restore that fails reconstruction sets `cached_tokens` to 0. Upstream wording for this field, from the oMLX usage-analytics page at tag v0.8.0 (Context7 library `/jundot/omlx`, served as the closest docs to 0.8.5): reused KV after reconstruction, alignment, trimming, and fallback; not lookups and not writes.

The `Chat completion:` line does **not** include that count. Confirmed in source (`omlx/server.py`, both the streaming and non-streaming `logger.info` format strings) and in `~/.omlx/logs/server.log` (2026-12-16 17:25:20): `prompt: 45619` and `stream_model_ttft=34.22s`, no cached field.

**INFO log (on at `info`).** Every successful restore logs, from `omlx.scheduler`:

`Prefix cache restore for <request_id>: source=paged cached=<n> suffix=<n> blocks=<n> lookup=<ms> reconstruct=<ms> promote=<bool>`

`cached` is `request.cached_tokens` after the N-1 trim, the same number that becomes `usage` when `prefill_resumed_tokens` is 0. Live tail (same log, 2026-12-16 17:23:05): `cached=20480 suffix=25139 blocks=5`. A miss logs nothing at INFO. A re-prefill of at least 4096 tokens (`_REPREFILL_INFO_MIN_TOKENS`) that still shared a full block with a recently stored sequence also logs `prefix cache: request <id> re-prefills <n> of <n> tokens (reused <n>); ...`. That second line is a divergence note, not the hit counter. DEBUG adds the partial/exact hit text and the decoded tokens around a divergence; leave `server.log_level` at `info`. Raising it to `debug` needs an edit of `server.log_level` in `~/.omlx/settings.json` and a restart of `com.portal5.omlx`. This lane did not change either.

The `Chat completion:` line has no request id (`[-]` in the file log), so match a restore line to a completion by timestamp. The usage field does not need that match.

## Cumulative only

`GET http://127.0.0.1:8085/api/status` (Bearer key from `~/.omlx/settings.json` `auth`; unauthenticated is 401) returns session totals since process start, not one request. Live read 2026-12-16: `version` `0.8.5`, `total_requests` 5957, `total_prompt_tokens` 74395865, `total_cached_tokens` 20138836, `cache_efficiency` 27.1. `cache_efficiency` is `cached / prompt * 100` (`omlx/server_metrics.py` `_build_snapshot`). Those totals add the same per-request `cached_tokens`.

`GET /admin/api/stats` (admin) adds `runtime_cache.models[].last_prefix_lookup` for the latest lookup only (`reused_kv_tokens`, `reprefill_tokens`, `prompt_tokens`, `block_size`). It does not list per-request history. `POST /admin/api/cache/probe` classifies a rendered prompt's blocks as hot, on disk, or cold without generating; it is a separate admin call, not a completion field.

Portal's `backend_introspect` reads `/v1/models/status` for `loaded` and `/api/status` for `active_requests` and `waiting_requests` only (`portal/platform/inference/router/backend_introspect.py`). It does not read `total_cached_tokens`. The streaming path forwards an engine usage object unchanged when the SSE frame has no choices (`portal/platform/inference/router/streaming.py`, the branch that yields the raw `data:` line). The casefile reader already asks for usage.

## Casefile receipt

`QueryBudget.cost()` now includes `model_cached_prompt_tokens`, the sum of `usage.prompt_tokens_details.cached_tokens` across reader calls (`portal/modules/security/core/casefile/reader.py`, `portal/modules/security/core/casefile/evidence.py`). A missing or non-int detail adds 0, so "engine said 0" and "field absent" look the same in the receipt. The INFO restore line is the check that distinguishes them.

`KNOWN_LIMITATIONS.md` P5-OMLX-PREFIX-CACHE-001 says that on oMLX 0.7.2, `cached_tokens` was the length of blocks just saved. That sentence does not match 0.8.5 source or the live restore lines above. This finding does not edit that entry.

## What the orchestrator runs

No oMLX restart. After a casefile reader round on this stack, the receipt `cost.model_cached_prompt_tokens` should equal the `cached=` value on the matching `Prefix cache restore` line when that call had no prefill pause (`prefill_resumed_tokens` 0). A cold call has no restore line and a 0 in both usage and the receipt. A receipt 0 beside a restore line with `cached` greater than 0 means the Pipeline dropped `prompt_tokens_details`.

```bash
# already-on log (no key, no restart)
grep "Prefix cache restore" ~/.omlx/logs/server.log | tail
# session totals; do not print the key
curl -sS -H "Authorization: Bearer ${OMLX_API_KEY}" http://127.0.0.1:8085/api/status
```
