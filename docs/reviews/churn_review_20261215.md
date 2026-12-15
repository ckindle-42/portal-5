# Churn review — six hottest files

**Base:** `ac5d95b815c7` (`lane/bench-1214-review`).
**Scope:** the six files named in `coding_task/generated/gen-churn-review-portal-5-f66bcc64.md`.
**Method:** read the named handlers and their call paths before reviewing the hot files, checked
recent file history, and exercised the compliance and tool-dispatch code paths read-only against a
copy of the live compliance store (`coding_task/scratch/store_probe.db`, copied from
`/Users/chris/projects/portal-5/portal/modules/compliance/data/compliance_store.db`). No runtime
source was changed in this review-only dispatch.

## Findings

### F1 — Disconnect on a streaming preamble leaks the detached RequestSlot

**Where:** `portal/platform/inference/router/streaming.py:2382-2407` (`_stream_with_preamble`) and
`streaming.py:2955-3127` (`_stream_with_chain`).

**Before (current HEAD):**

```python
    # Empty role chunk — starts Open WebUI typing indicator with zero latency.
    yield _make_chunk({"role": "assistant", "content": ""})
    ...
    outcome = "interrupted"
    try:
        async with _closing_frames(...) as frames:
            async for chunk in frames:
                yield chunk
        outcome = "complete"
    ...
    finally:
        trace_note(outcome=outcome)
        trace_span("stream.finished", outcome=outcome)
        slot.release()
        finalize_trace()
```

(The chain has the same shape: `yield _make_chunk(...)` at `:2955`, optional status yield at
`:2961`, then `try:` at `:2967` with `slot.release()`/`finalize_trace()` only in the `finally` at
`:3123-3127`.)

**After (current control flow):** if the client disconnects after the preamble yield and before the
generator is resumed, `aclose()` injects `GeneratorExit` at the `yield`; the `try/finally` block has
not been entered, so `slot.release()` and `finalize_trace()` never run. This contradicts
`_stream_with_preamble`'s own docstring ("slot.release() is called in finally:, which catches client
disconnects after the preamble yield but before the backend connection starts"). The handler's
`finally` calls `slot.release_if_attached()`, which is a no-op because `_select_stream_fn` already
called `slot.detach()`.

### F2 — Streamed tool-text holdback can be overwritten by the download/link guards

**Where:** `portal/platform/inference/router/streaming.py:1572-1589`
(`_apply_sse_content_filters`).

**Before (current HEAD):**

```python
    orig_ct = delta.get("content")
    if hop_state.holdback is not None and orig_ct and isinstance(orig_ct, str):
        shown = hop_state.holdback.feed(orig_ct)
        if shown != orig_ct:
            if not shown:
                return line, delta, choice, obj, True
            delta = dict(delta, content=shown)
            ...
            line = f"data: {json.dumps(obj)}"
    if isinstance(orig_ct, str) and orig_ct:
        shown_dl = turn.link_guard.feed(turn.download_lines.feed(orig_ct))
        if shown_dl != orig_ct:
            delta = dict(delta, content=shown_dl)
            ...
```

**After (current control flow):** the downstream `download_lines` and `link_guard` filters are fed
`orig_ct` (the pre-holdback text, including `<tool_call>`/markup the holdback withheld), and on any
change they rewrite `delta["content"]` from that pre-holdback text, dropping the holdback result and
exposing the withheld markup. Their internal state is also fed text the client never saw. They
should receive/rewrite `shown` (the post-holdback content), not `orig_ct`.

### F3 — Pipeline-only `portal_bite_max_hops` reaches chain hop engines

**Where:** `portal/platform/inference/router/streaming.py:3032, 3076-3090, 3394-3395`.

**Before (current HEAD):**

```python
# _build_streaming_request
    if not _has_tools:
        backend_body.pop("portal_bite_max_hops", None)
```

```python
# _stream_with_chain, no-tools hop
                hop_body = {
                    k: v
                    for k, v in {
                        **body,
                        "model": hop_model,
                        "stream": True,
                        "messages": [...],
                        "tools": None,
                        "tool_choice": None,
                    }.items()
                    if v is not None
                }
```

**After (current control flow):** for a tool-using workspace `_build_streaming_request` leaves
`portal_bite_max_hops` in `backend_body`; both chain hop body builders copy every body key except
`tools`/`tool_choice` (tool-hop at `:3031-3039`) or the explicit `None` values (no-tools hop at
`:3076-3090`) and post the result directly. A bite request with `portal_bite_max_hops` and a chain
hop therefore sends that Pipeline-private field to the engine. (The tool-loop path strips it from
its copy in `_init_stream_tool_loop` at `:1407-1411`.)

### F4 — `_with_portal_timings` yields the handoff notice before its cleanup scope exists

**Where:** `portal/platform/inference/router/handlers.py:262-264, 279-305`.

**Before (current HEAD):**

```python
    seen = {"usage": False, "done": False}
    notice = take_handoff_notice()
    if notice:
        yield _content_chunk("chatcmpl-handoff", "auto", notice)

    ...
    source_iter = _with_tool_result_guard(
        _stream_with_request_deadline(source, timeout_s), workspace_id, usage_wanted
    )
    try:
        ...
    finally:
        await _close_async_iterator(source_iter)
```

**After (current control flow):** if the client disconnects while suspended at the handoff-notice
yield, `source_iter` was never constructed and the `try/finally` is never entered; the wrapped
`_stream_with_preamble`/`_stream_with_chain` generator was never started, so its
`slot.release()`/`finalize_trace()` (and `_with_tool_result_guard`'s close) never run. The notice
yield must be inside the protected scope that both constructs and closes `source_iter`.

### F5 — Raw-byte substring matching for `[DONE]` can split a content frame

**Where:** `portal/platform/inference/router/handlers.py:326-340`
(`_forward_stream_until_done`).

**Before (current HEAD):**

```python
    async for chunk in source_iter:
        raw = chunk.encode() if isinstance(chunk, str) else bytes(chunk)
        if b'"usage"' in raw:
            seen["usage"] = True
        marker = b"data: [DONE]"
        if marker in raw:
            before, separator, after = raw.partition(marker)
            if before:
                yield before
            for frame in closing_frames():
                yield frame
            yield separator + after
            seen["done"] = True
            return
        yield raw
```

**After (current control flow):** `raw` is a complete SSE frame whose JSON content can contain the
literal bytes `data: [DONE]` (e.g. a model explaining SSE). A content delta containing `data: [DONE]`
is split at that substring, emitting a truncated/invalid JSON fragment followed by the closing
timing frame, and returns immediately, dropping the remainder of the source stream. This should key
on an SSE line/frame boundary, not a raw substring.

### F6 — Non-streaming prefill/capacity `BackendRequestError` bypasses the chat-UI give-up path

**Where:** `portal/platform/inference/router/handlers.py:1560-1570` (with `_give_up` at
`:1473-1504`).

**Before (current HEAD):**

```python
        except BackendRequestError as exc:
            if not is_last and is_omlx_capacity_refusal(exc.status_code, exc.detail):
                capacity_exc = exc
                ...
                continue
            _record_error(workspace_id, f"backend_http_{exc.status_code}")
            trace_span("backend.attempt", backend=backend.id, outcome=f"http_{exc.status_code}")
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
```

**After (current control flow):** `_raise_prefill_capacity_error` (`non_streaming.py:222-225`)
raises `BackendRequestError(400, ...)` after an oMLX prefill refusal. On the last (or only)
candidate `is_last` is true, so the capacity-refusal branch is skipped and the handler raises HTTP
400 directly instead of routing it through `capacity_exc` to `_give_up`: a chat-UI client gets an
error status and no answer completion, and `no_answer.record_api/chat_reply` accounting is skipped.
(The malformed-request case is intentionally a direct 4xx per `BackendRequestError`'s docstring; the
defect is that the capacity refusal is handled by the same last-candidate path.) `_give_up`'s
docstring and commit `65a6be885` say every non-stream give-up path, including a capacity refusal,
reaches a chat completion for a chat-UI audience.

### F7 — Non-streaming chain forwards the original body, including Pipeline-private markers

**Where:** `portal/platform/inference/router/non_streaming.py:404-415, 428-432` (caller passes the
original `body` from `handlers.py:1598-1606`).

**Before (current HEAD):**

```python
        hop_body = {
            **body,
            "model": hop_model,
            "stream": True,
            "messages": [...],
            "tools": None,
            "tool_choice": None,
        }
        hop_body = {k: v for k, v in hop_body.items() if v is not None}
        hop_url, hop_body = resolve_hop_target(...)
        ...
            async with _http_client.stream(
                "POST",
                hop_url,
                json=hop_body,
                **workspace_request_kwargs(_http_client, workspace_id),
            ) as resp:
```

**After (current control flow):** `_prepare_ns_request_body` pops `portal_client_tools_only`,
`portal_no_tools`, `portal_bite_max_hops` and `_post_fitted` strips `_portal_tool_source` only from
the primary `req_body` copy. The chain hop is built from the original `body` passed by the handler,
so supported Pipeline markers (`portal_client_tools_only`, `portal_no_tools`,
`portal_bite_max_hops`, `portal_bite_persona`, `portal_bite_tools` if present after handler) can be
serialized to the engine. This is the still-present prior-review F1 on this path.

### F8 — Non-object JSON tool arguments crash `_dispatch_tool_call` despite its never-raises contract

**Where:** `portal/platform/inference/router/tools.py:628-646` (and `_unwrap_tool_name_envelope`
`:223-234`; re-raise at `:684-695`).

**Before (current HEAD):**

```python
    try:
        arguments = json.loads(arguments_str) if arguments_str else {}
    except json.JSONDecodeError:
        ...
        return {...error...}
    arguments = _unwrap_tool_name_envelope(arguments)
    _apply_tool_model_default(workspace_id, tool_name, arguments)
```

**After (current control flow):** `json.loads("[]")`, `json.loads('"foo"')` or `json.loads("123")`
is valid JSON and returns a list/str/int; `_unwrap_tool_name_envelope` immediately calls
`arguments.get("parameters")` (`tools.py:231`), raising `AttributeError`. I reproduced this against
the repo code: all three argument strings returned `RAISED AttributeError ... has no attribute
'get'`. The exception escapes `_dispatch_tool_call`, violating the docstring's "**Never raises**"
contract and turning a model argument-shape error into a stream/attempt failure rather than a
`tool_arg_parse` tool message. The `except Exception` branch at `:684-695` likewise re-raises (only
`ToolResultGuardError` is meant to escape).

### F9 — `compliance_requirement` embeds the Python repr of the clip metadata in verbatim text

**Where:** `portal/modules/compliance/tools/compliance_mcp.py:1661-1664` (`_ceiling`).

**Before (current HEAD):**

```python
        kept, note = _clip(text, remaining)
        clipped.append({"where": where, "kept": remaining, "omitted_chars": len(text) - remaining})
        remaining = 0
        return kept + (f"\n{note}" if note else "")
```

**After (current control flow):** `addressing._clip` returns `(text, note_dict)` where `note` is a
metadata dict (as used by `**note` in `compliance_read:1936` and by truthiness at `:2656/:3291`).
`_ceiling` interpolates that dict with `f"\n{note}"`, appending a Python dict repr to the returned
`verbatim_text`/atom text. Read-only probe against a copy of the live store:

```text
$ COMPLIANCE_DB_PATH=$PWD/coding_task/scratch/store_probe.db uv run python - <<'PY'
... c.compliance_requirement("CIP-007-6 R2", max_chars=500) ...
==== CIP-007-6 R2 500 found True error None granularity rollup
truncation clipped count 3
 part CIP-007-6 R2 Part 2.2 len 223 TAIL "At least once every 35 calendar days, evaluate security patches for applicability that have been released since the last evaluation from th
{'truncated': True, 'returned_chars': 139, 'total_chars': 182, 'omitted_chars': 43}"
budget_exhausted_by= CIP-007-6 R2 Part 2.4:verbatim_text
clipped= ['CIP-007-6 R2 Part 2.2:verbatim_text', 'CIP-007-6 R2 Part 2.3:verbatim_text', 'CIP-007-6 R2 Part 2.4:verbatim_text']
```

The clip metadata already lives in `response["truncation"]["clipped"]`; it must not be appended to
the text. Also `budget_exhausted_by` at `:1679` takes `clipped[-1]["where"]` (the last zero-kept
clip, `Part 2.4`, rather than `Part 2.2` which exhausted the budget and zeroed `remaining`).

### F10 — Store-fallback compliance parts omit the delivered part shape; `nerc_cip_requirement` crashes

**Where:** `portal/modules/compliance/tools/compliance_mcp.py:317-327` (store parts appended
unnormalized), `:420-432` (legacy wrapper expects `effectivity`/`temporal_label`), and
`:436-440` (`_part_requirement_id` doubles the requirement for these parts).

**Before (current HEAD):**

```python
if selected_revision_ids:
    carried = {n.standard for n in hits}
    store_parts = store_nodes_for_revisions(conn, selected_revision_ids, exclude_standards=carried)
    for node_id, entry in store_parts.items():
        if want in re.sub(r"\s+", "", node_id).upper() or not re.search(r"R\d+", want):
            parts.append(entry)
```

and in `nerc_cip_requirement`:

```python
    if result.get("found") and result.get("granularity") == "exact" and len(result["parts"]) == 1:
        part = result["parts"][0]
        return {
            **result,
            ...
            "valid_from": part["effectivity"]["valid_from"],
            "lifecycle_state": (
                "EFFECTIVE" if part["temporal_label"] == "current" else "HISTORICAL"
            ),
        }
```

**After (current control flow):** `store_nodes_for_revisions` (`temporal_selection.py:190-200`)
returns dicts with `id`, `standard` (which includes the requirement, e.g. `CIP-007-7.1 R1`),
`requirement`, `part`, `clauses`, `source` — no `verbatim_text`, `atoms`, `expression`,
`conditions`, `effectivity` or `temporal_label`. `compliance_requirement(..., max_chars=...)` runs
them through `_ceiling`, which adds an empty `verbatim_text` (the text is only in `clauses`), and
`nerc_cip_requirement` raises `KeyError: 'effectivity'`. Read-only probe against the store copy:

```text
=== CIP-007-7.1 R1 Part 1.1 err None found True granularity exact
sel ['7.1']
 part keys ['clauses', 'id', 'part', 'requirement', 'source', 'standard', 'verbatim_text'] id CIP-007-7.1 R1 Part 1.1 vt '' clauses ['Disable or prevent unneeded routable protocol network accessibility on each Applicable System, per system capability.']
--- nerc wrapper
Traceback (most recent call last):
  File ".../portal/modules/compliance/tools/compliance_mcp.py", line 428, in nerc_cip_requirement
    "valid_from": part["effectivity"]["valid_from"],
                  ~~~~^^^^^^^^^^^^^
KeyError: 'effectivity'
```

`_part_requirement_id` also builds `f"{part['standard']} {part['requirement']}"` for these entries,
producing `CIP-007-7.1 R1 R1` (probe: `part standard: CIP-007-7.1 R1`, `part requirement: R1`). The
store-fallback entry needs the same delivered-part contract (or a separate formatting path) before
being appended.

### F11 — Resident-oMLX prefill room loop can over-evict idle residents while an unload is settling

**Where:** `portal/platform/inference/load_guard.py:3689-3722` (`_free_for_resident_omlx`).

**Before (current HEAD):**

```python
            while True:
                status = await self._omlx_status(client)
                used = (status or {}).get("current_model_memory")
                if status is None or used is None:
                    return
                shortage = -_omlx_prefill_reserve(status, float(used))
                ...
                freed, queued, _, _, unloads = await self._free_omlx(
                    client, shortage, float(used), exclude={model} | attempted_omlx
                )
                attempted_omlx.update(str(entry["model"]) for entry in unloads)
                queued_omlx.update(queued)
                covered = freed + sum(free.size for free in queued.values())
                ...
                if covered < shortage:
                    ...
                    newly = await self._free_ollama(
                        client, base,
                        {n: s for n, s in resident.items() if n not in requested_ollama},
                        want=shortage - covered,
                        ...
                    )
                    requested_ollama.update(newly)
                ...
                await asyncio.sleep(min(_POLL_S, max(0.0, settle - time.monotonic())))
```

**After (current control flow):** each loop recomputes `shortage` from the same stale
`current_model_memory` while an accepted oMLX unload is still settling (oMLX unload is async and
the counter can lag for seconds; the file itself documents the 202 settle window). `queued_omlx` and
`requested_ollama` accumulate from prior iterations, but `shortage` is never reduced by them:
`_free_omlx(..., shortage, ...)` and `_free_ollama(..., want=shortage - covered, ...)` use only the
current iteration's `covered`. With `_POLL_S = 0.5` and a 4.6 s settle window, one prefill-room
shortage can successively evict additional idle oMLX models (each excluded via `attempted_omlx`) and
additional Ollama residents (each filtered out of the next `resident` view) before the first unload's
release is reflected. The `settle` cap bounds the loop but not the number of evictions. The loop
should subtract outstanding queued/requested bytes from the shortage, or wait on the pending set
before issuing another free, matching `_advance_omlx_own_residents`'s pending accounting.

### F12 — `plan()` and `seat_fit()` do not model the guards' prefill-safe-zone / held-seat reservation

**Where:** `portal/platform/inference/load_guard.py:3742-3777, 3811-3833, 3900-3915`.

**Before (current HEAD):**

```python
# plan
headroom = None if st is None else (_budget_bytes(st) - float(st.get("current_model_memory") or 0))
...
available = (
    None if headroom is None
    else self._ollama_available(headroom, resident, idle_ollama) + freeable_omlx - _MARGIN
)
...
"fits": None if available is None else need <= available,
```

**After (current control flow):** admission applies additional limits that `plan`/`seat_fit` do not:
oMLX cold loads are admitted only inside `_OMLX_PREFILL_ZONE` (`_omlx_available` at `:698-701`,
used by `_check_omlx_ollama_capacity` at `:3570-3572`), and an Ollama cold load is capped by
`_hold_seat_prefill_room` / `_omlx_ollama_load_cap` (`:3006-3037`, `:3095-3099`) to leave loaded
oMLX seats their prefill share. Both measurement helpers compare against the raw
`_budget_bytes - used + idle - margin` budget (and `seat_fit` flags `fits_omlx` without the zone),
so they can report `fits: true` / `over_budget: false` for a seat that admission will refuse
(`LoadRefusedError` → 507 upstream). No live model-size probe was run for this finding; it is a
code-path comparison only.

## Per-file verdicts

- **`portal/platform/inference/router/streaming.py` — F1, F2, F3.** Reviewed `_stream_with_preamble`
  / chain lifecycle, tool-loop holdback filters, hop framing, stream usage closing, tool dispatch
  wrappers and chain dispatch. No other defect established.
- **`portal/platform/inference/router/handlers.py` — F4, F5, F6.** Reviewed request context setup,
  timed stream wrapper, deadline pump, non-streaming dispatch, compliance handoff, and Anthropic
  translation. No other defect established.
- **`portal/modules/compliance/tools/compliance_mcp.py` — F9, F10.** Reviewed requirement/ceiling
  assembly, read/search ceilings, crosswalk/blend traceability and MCP route dispatch. F9 and F10
  were exercised read-only against the copied live store; no live model or write was used.
- **`portal/platform/inference/router/non_streaming.py` — F7.** Reviewed tool-loop state, synthesis
  bodies, retries, chain hops and timeout/capacity paths. No other defect established.
- **`portal/platform/inference/router/tools.py` — F8.** Reviewed tool-call parsing, whitelist and
  dispatch, hop scheduling, repeat guard and workspace tool attachment. F8 was reproduced against
  the repo function; no live MCP call was made.
- **`portal/platform/inference/load_guard.py` — F11, F12.** Reviewed admission paths, free
  accounting, release files, oMLX/Ollama resident sizing, job reclaim and measurement helpers.
  F11 is a source-path finding; F12 is a source comparison, not a live measurement.

## Evidence / gates

This dispatch adds only this review note; it changes no runtime or test source. The review note's
read-only probes used the copied compliance store under `coding_task/scratch/` (copied from
`/Users/chris/projects/portal-5/portal/modules/compliance/data/compliance_store.db`); no live
service, model, `.env`, or production store was written. The `./scripts/smoke_stream.sh` gate is
not applicable to a review-only change (no streaming source was modified).

- `uv run pytest tests/unit/ -q`: see final report block (run against the review-note tree).
- `uv run ruff check . && uv run ruff format --check .`: see final report block.
- `bash scripts/ci_local.sh`: see final report block.
- `diff_lint.py --brief ...`: see final report block.
