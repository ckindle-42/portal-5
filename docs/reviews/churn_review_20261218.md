# Churn review — six hottest files

**Base:** `620fee303899d4d1281a47ebbd88870160c9c61f` (`lane/churn-review-portal-1218`).
**Scope:** the six files named in `coding_task/generated/gen-churn-review-portal-5-f66bcc64.md`.
**Method:** wiki search of pipeline routing / load-guard / compliance docs, then a
source walk of the named files and their call paths. Recent history after
2026-12-15 was re-read (`2c824db59` … `5543dd446`). Compliance probes ran
read-only against a copy of the live store
(`coding_task/scratch/store_probe.db`, copied from
`/Users/chris/projects/portal-5/portal/modules/compliance/data/compliance_store.db`).
Component probes imported the repo functions. No runtime source was changed.

The generated brief's census (2026-12-14) named these files at 38× / 37× / 26× /
24× / 23× / 21×. A fresh `git log --since=2026-11-23 --format=%H -- <path>` at
this HEAD gives:

| File | Commits since 2026-11-23 |
|---|---:|
| `portal/platform/inference/router/streaming.py` | 47 |
| `portal/platform/inference/router/handlers.py` | 43 |
| `portal/modules/compliance/tools/compliance_mcp.py` | 27 |
| `portal/platform/inference/router/non_streaming.py` | 27 |
| `portal/platform/inference/router/tools.py` | 26 |
| `portal/platform/inference/load_guard.py` | 25 |

The six named files are still the review set. Live Pipeline `/health` at review
time reported `build_sha` `5543dd446909822ea9d27f127da603d539d66a1b` (the
DFlash load-guard commit on this HEAD's first-parent history).

## Findings

### F1 — Disconnect on a streaming preamble leaks the detached RequestSlot

**Where:** `portal/platform/inference/router/streaming.py:2419-2445`
(`_stream_with_preamble`) and `streaming.py:3033-3205` (`_stream_with_chain`).
`_select_stream_fn` (`streaming.py:3509-3550`) detaches the slot before the
generator starts. `chat_completions.finally` (`handlers.py:2337-2338`) calls
`slot.release_if_attached()`, which is a no-op after detach.

**Before (current HEAD):**

```python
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
        slot.release()
        finalize_trace()
```

**After (current control flow):** the preamble `yield` sits outside the
`try/finally`. If the client disconnects after that yield and before the
generator is resumed, `aclose()` injects `GeneratorExit` at the yield; the
`try/finally` has not been entered, so `slot.release()` and `finalize_trace()`
never run. `_stream_with_preamble`'s docstring (`streaming.py:2386-2389`) says
the `finally` catches disconnects after the preamble yield. The chain has the
same shape: preamble yield at `:3033`, optional status yield at `:3035-3039`,
`try:` at `:3045`, cleanup only in `finally` at `:3201-3205`.
`_stream_with_tool_loop` (`streaming.py:862-883`) starts its `try` before the
first yield, so the tool-loop path is not this defect.

**Severity:** stability. A disconnected no-tools or chain turn can hold the
concurrency slot until process restart.

### F2 — Streamed tool-text holdback is overwritten when download/link guards rewrite the delta

**Where:** `portal/platform/inference/router/streaming.py:1573-1599`
(`_apply_sse_content_filters`).

**Before (current HEAD):**

```python
    orig_ct = delta.get("content")
    if hop_state.holdback is not None and orig_ct and isinstance(orig_ct, str):
        shown = hop_state.holdback.feed(orig_ct)
        if shown != orig_ct:
            ...
            delta = dict(delta, content=shown)
            ...
    if isinstance(orig_ct, str) and orig_ct:
        shown_dl = turn.link_guard.feed(turn.download_lines.feed(orig_ct))
        if shown_dl != orig_ct:
            delta = dict(delta, content=shown_dl)
```

**After (current control flow):** the download and link filters are fed
`orig_ct` (pre-holdback text) and, on any rewrite, replace `delta["content"]`
from that pre-holdback text. Component probe against the repo functions:

```text
CONTENT 'Download report.docx from /tmp/report.docx\nHello <tool_call>'
  holdback 'Download report.docx from /tmp/report.docx\nHello '
  intended filters(shown) 'Hello '
  emitted 'Hello <tool_call>'

CONTENT 'See [report.docx](http://example.invalid/report.docx) and <tool_call>'
  holdback 'See [report.docx](http://example.invalid/report.docx) and '
  intended filters(shown) 'See  and '
  emitted 'See  and <tool_call>'
```

The withheld `<tool_call>` markup reaches the client whenever the download or
link guard also rewrites the same delta. The filters should consume the
post-holdback `shown` text.

**Severity:** breaks-results on tool-using streams that also emit unbacked
download lines or office links.

### F3 — Pipeline-only `portal_bite_max_hops` reaches chain hop engines

**Where:** `portal/platform/inference/router/streaming.py:3110-3117`,
`:3154-3168`, `:3472-3473`.

**Before (current HEAD):**

```python
    if not _has_tools:
        backend_body.pop("portal_bite_max_hops", None)
```

```python
                hop_body = {
                    **{k: v for k, v in body.items() if k not in ("tools", "tool_choice")},
                    "model": hop_model,
                    ...
                }
```

**After (current control flow):** a tool-using workspace leaves
`portal_bite_max_hops` on `backend_body`. `_stream_with_chain` receives that
body. Follow-on hop builders copy every remaining key and post it. The tool
loop pops the field from its own copy (`streaming.py:1377-1379`); a no-tools
follow-on hop does not. Hop 0 of a no-tools request is clean because
`_build_streaming_request` pops the field when tools are off.

**Severity:** stability. The engine sees a Pipeline-private field.

### F4 — `_with_portal_timings` yields the handoff notice before its cleanup scope exists

**Where:** `portal/platform/inference/router/handlers.py:269-313`.

**Before (current HEAD):**

```python
    notice = take_handoff_notice()
    if notice:
        yield _content_chunk("chatcmpl-handoff", "auto", notice)
    ...
    source_iter = _with_tool_result_guard(...)
    try:
        ...
    finally:
        await _close_async_iterator(source_iter)
```

**After (current control flow):** if the client disconnects while suspended at
the handoff-notice yield, `source_iter` was never constructed and the
`try/finally` is never entered. The inner stream generator was never started,
so its `slot.release()` / `finalize_trace()` never run. Combined with F1, a
handoff notice on a no-tools stream can leak the slot even before the preamble.

**Severity:** stability.

### F5 — Raw-byte substring matching for `[DONE]` can split a content frame

**Where:** `portal/platform/inference/router/handlers.py:328-348`
(`_forward_stream_until_done`).

**Before (current HEAD):**

```python
        marker = b"data: [DONE]"
        if marker in raw:
            before, separator, after = raw.partition(marker)
```

**After (current control flow):** `raw` is a complete SSE frame. A content
delta whose JSON string contains the literal `data: [DONE]` matches. Component
probe:

```text
seen {'usage': False, 'done': True}
FRAME b'data: {"id": "x", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"content": "the terminator is '
FRAME b'data: CLOSING\n\n'
FRAME b'data: [DONE] in SSE"}, "finish_reason": null}]}\n\n'
```

The remainder of the source stream is dropped. The check should key on an SSE
line/frame boundary.

**Severity:** breaks-results when a model writes that terminator text.

### F6 — Non-streaming last-candidate capacity refusal skips `_give_up`

**Where:** `portal/platform/inference/router/handlers.py:1782-1792`, with
`_give_up` at `:1481-1511` and `_raise_prefill_capacity_error` at
`non_streaming.py:238-241`.

**Before (current HEAD):**

```python
        except BackendRequestError as exc:
            if not is_last and is_omlx_capacity_refusal(exc.status_code, exc.detail):
                capacity_exc = exc
                ...
                continue
            ...
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
```

**After (current control flow):** `_try_non_streaming` raises
`BackendRequestError(400, ...)` after an oMLX prefill refusal
(`non_streaming.py:2277`). On the last (or only) candidate `is_last` is true,
so the capacity branch is skipped and the handler raises HTTP 400. The
post-loop `_give_up` path (`handlers.py:1805-1807`) is never reached.
`_dispatch_non_streaming`'s docstring (`handlers.py:1723-1726`) and
`_give_up` say a chat-UI audience gets a completion rather than an error
status. A 507 capacity `BackendRequestError` on the last candidate takes the
same raise.

**Severity:** breaks-results for a chat-UI turn whose last candidate is a
capacity refusal.

### F7 — Non-streaming chain forwards the original body, including Pipeline-private markers

**Where:** `portal/platform/inference/router/non_streaming.py:420-432`; caller
`handlers.py:1568-1576` passes the original `body`.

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
```

**After (current control flow):** `_prepare_ns_request_body` pops
`portal_bite_max_hops`, `portal_client_tools_only`, and `portal_no_tools` from
the primary `req_body` copy (`non_streaming.py:1436-1452`). `apply_eval_scope`
/ `apply_bite_tool_scope` pop `portal_eval`, `portal_backend`,
`portal_bite_persona`, and `portal_bite_tools` from that copy as well. The
chain hop is built from the original handler `body`, so those markers can be
serialized to the engine. `_post_fitted` (`non_streaming.py:1103`) strips only
`_portal_tool_source`.

**Severity:** stability.

### F8 — Non-object JSON tool arguments crash `_dispatch_tool_call` despite its never-raises contract

**Where:** `portal/platform/inference/router/tools.py:628-646` and
`_unwrap_tool_name_envelope` at `:223-233`. Docstring `:565-567` says
**Never raises**.

**Before (current HEAD):**

```python
        arguments = json.loads(arguments_str) if arguments_str else {}
    ...
    arguments = _unwrap_tool_name_envelope(arguments)
```

```python
    params = arguments.get("parameters")
```

**After (current control flow):** `json.loads("[]")`, `json.loads('"foo"')`,
and `json.loads("123")` succeed and return a list/str/int.
`_unwrap_tool_name_envelope` then calls `.get`. Component probe:

```text
ARGS [] RAISED AttributeError 'list' object has no attribute 'get'
ARGS "foo" RAISED AttributeError 'str' object has no attribute 'get'
ARGS 123 RAISED AttributeError 'int' object has no attribute 'get'
```

The exception escapes `_dispatch_tool_call`, so a model argument-shape error
becomes a stream/attempt failure rather than a `tool_arg_parse` tool message.
The `except Exception` branch at `:684-695` re-raises.

**Severity:** breaks-results on a malformed tool-call hop.

### F9 — `compliance_requirement` embeds the Python repr of clip metadata in verbatim text

**Where:** `portal/modules/compliance/tools/compliance_mcp.py:1661-1664`
(`_ceiling`). `addressing.clip` (`portal/modules/compliance/core/addressing.py:14-23`)
returns `(text, note_dict)`.

**Before (current HEAD):**

```python
        kept, note = _clip(text, remaining)
        clipped.append({"where": where, "kept": remaining, "omitted_chars": len(text) - remaining})
        remaining = 0
        return kept + (f"\n{note}" if note else "")
```

**After (current control flow):** `_clip_revised_sections` (`:1284-1287`) and
`compliance_read` (`:1929-1937`) keep the note beside the text. `_ceiling`
interpolates the dict into the returned string. Read-only probe against the
copied live store:

```text
==== F9 CIP-007-6 R2 500 found True error None granularity rollup
truncation clipped count 3 budget_exhausted_by CIP-007-6 R2 Part 2.4:verbatim_text
clipped ['CIP-007-6 R2 Part 2.2:verbatim_text', 'CIP-007-6 R2 Part 2.3:verbatim_text', 'CIP-007-6 R2 Part 2.4:verbatim_text']
 part CIP-007-6 R2 Part 2.2 len 223 TAIL "...from th\n{'truncated': True, 'returned_chars': 139, 'total_chars': 182, 'omitted_chars': 43}"
```

The clip metadata already lives in `response["truncation"]["clipped"]`.
`budget_exhausted_by` (`:1679`) also names `clipped[-1]`, the last zero-kept
clip (`Part 2.4`), rather than `Part 2.2` which exhausted the budget.

**Severity:** breaks-results. A truncated requirement read returns a Python
dict repr as if it were regulatory text.

### F10 — Store-fallback parts omit the delivered-part contract; `nerc_cip_requirement` crashes; a no-R query can serve the wrong revision

**Where:** `compliance_mcp.py:320-327` (store parts appended unnormalized),
`:420-432` (`nerc_cip_requirement` reads `effectivity` / `temporal_label`),
`:436-440` (`_part_requirement_id`). Store shape:
`portal/modules/compliance/core/temporal_selection.py:190-202`.

**Before (current HEAD):**

```python
            for node_id, entry in store_parts.items():
                if want in re.sub(r"\s+", "", node_id).upper() or not re.search(r"R\d+", want):
                    parts.append(entry)
```

```python
            "valid_from": part["effectivity"]["valid_from"],
            "lifecycle_state": (
                "EFFECTIVE" if part["temporal_label"] == "current" else "HISTORICAL"
            ),
```

**After (current control flow):** `store_nodes_for_revisions` returns
`id`, `standard`, `requirement`, `part`, `clauses`, `source` — no
`verbatim_text`, `atoms`, `effectivity`, or `temporal_label`. `_ceiling` then
writes an empty `verbatim_text` because the text lives only in `clauses`.
`_parts_delivery` (`:1695`) treats empty `verbatim_text` as missing.
`_part_requirement_id` builds `f"{standard} {requirement}"`, and store
`standard` already includes the requirement.

Read-only probes against the copied live store:

```text
=== CIP-007-7.1 R1 Part 1.1 valid_at=2028-07-01 found True gran exact
 first keys ['clauses', 'id', 'part', 'requirement', 'source', 'standard', 'verbatim_text']
 vt_len 0 clauses True effectivity None
 nerc RAISED KeyError 'effectivity'
 part_requirement_id CIP-007-7.1 R1 R1 standard CIP-007-7.1 R1 requirement R1

TODAY CIP-007-7.1 found True gran rollup n 20
 selected version 6
 ids ['CIP-007-6 R1 Part 1.1', ...]
 vt0 ''
 sources ['canonical store decomposition (revision not in the pinned register)']
 delivery complete False missing [all 20 parts]
```

Today's `CIP-007-7.1` query has no `R\d+`, so the store fallback appends every
selected (v6) node even though the register is pinned to CIP-007-6 and the
query named 7.1. Register-path `CIP-007-6 R2 Part 2.2` still returns the full
part shape and `nerc_cip_requirement` succeeds.

**Severity:** breaks-results. Future-revision reads return empty verbatim
text; the compatibility wrapper raises; a present-day 7.1 query can return
the current revision's store decompositions.

### F11 — Resident-oMLX prefill room loop can over-evict while an unload is settling

**Where:** `portal/platform/inference/load_guard.py:3826-3857`
(`_free_for_resident_omlx`). Contrast `_advance_omlx_own_residents`
(`:3541-3545`), which waits on `_omlx_unloads_pending` before issuing another
free.

**Before (current HEAD):**

```python
                shortage = -_omlx_prefill_reserve(status, float(used))
                ...
                freed, queued, _, _, unloads = await self._free_omlx(
                    client, shortage, float(used), exclude={model} | attempted_omlx
                )
                ...
                covered = freed + sum(free.size for free in queued.values())
                if covered < shortage:
                    newly = await self._free_ollama(..., want=shortage - covered, ...)
                ...
                await asyncio.sleep(min(_POLL_S, max(0.0, settle - time.monotonic())))
```

**After (current control flow):** each iteration recomputes `shortage` from
`current_model_memory` while an accepted unload may still be settling. The
file documents that a 202 reclaim can take seconds while the counter reads
flat (`load_guard.py:33-36`). `queued_omlx` and `requested_ollama` accumulate,
but the next `_free_omlx(..., shortage, ...)` / `_free_ollama(..., want=shortage - covered)`
use only the current iteration's `covered`. With `_POLL_S` and a multi-second
settle window, one shortage can evict additional idle residents before the
first release is visible. This is a source-path finding; no live reclaim was
run.

**Severity:** stability.

### F12 — `plan()` and `seat_fit()` do not apply the prefill-safe zone admission uses

**Where:** `load_guard.py:3877-3924` (`plan`), `:3946-3968` and `:4035-4038`
(`seat_fit` / `_seat_row`). Admission uses `_omlx_available`
(`:700-703`) and `_omlx_prefill_reserve` (`:706-709`).

**Before (current HEAD):**

```python
            headroom = (
                None
                if st is None
                else (_budget_bytes(st) - float(st.get("current_model_memory") or 0))
            )
...
            else self._ollama_available(headroom, resident, idle_ollama) + freeable_omlx - _MARGIN
...
        fits_omlx = omlx_gib is not None and available is not None and omlx_gib * _GIB <= available
```

**After (current control flow):** oMLX cold loads are admitted only inside
`ceiling * _OMLX_PREFILL_ZONE`. `plan` / `seat_fit` compare against the raw
budget minus used plus idle, minus margin. `seat_fit` reports
`omlx_prefill_zone` (`:3986`) but `_seat_row` still flags `fits_omlx` from the
unzoned `available`. A seat can be reported `fits: true` / `over_budget: false`
and then be refused at admission. Live `GET /admin/seat-fit` from this lane
returned HTTP 405 (`allow: POST`, body `{"detail":"Method Not Allowed"}`), so
no live seat-fit numbers are claimed.

**Severity:** stability for operators using `/admin/load-plan` and
`/admin/seat-fit`.

### F13 — oMLX idle eviction still has a check-to-unload window

**Where:** `load_guard.py:1776-1786` (`_omlx_idle_models`) and `:1944-1947`
(`_free_omlx`).

**Before (current HEAD):** idle selection checks `self.busy` and
`self._active_elsewhere`, then `_free_omlx` posts
`/admin/api/models/{id}/unload` with no activity-lock reservation between the
snapshot and the POST.

**After (current control flow):** a request on another worker can install its
activity lease after the idle snapshot and before the unload POST. Whether
oMLX interrupts the new request or refuses the unload is an engine behaviour
this lane did not observe. The Nov 25 routing review recorded the same window;
it is still present at this HEAD.

**Severity:** stability. Live reproduction is still required.

### F14 — Failover protection remains process-local

**Where:** `load_guard.py:647`, `:891`, `:1307-1334`.

**Before (current HEAD):** `_failover_protected` is an in-memory dict on each
`LoadGuard`. Activity leases are cross-worker file locks; the 300 s failover
deadline is not.

**After (current control flow):** worker A can protect the seat that served a
failover; worker B's later admission has no protection entry and can select
that seat as an idle eviction candidate. Still present at this HEAD.

**Severity:** stability.

### F15 — Busy-aware routing still does not see a cold-load admission wait

**Where:** `handlers.py:1127` (`omlx_engine_busy`), `load_guard.py:1866-1877`
(`omlx_engine_busy`), `:3752-3778` (`admit_omlx`).

**Before (current HEAD):** `omlx_engine_busy` counts pipeline `_omlx_in_flight`
and oMLX `active_requests` / `waiting_requests`. `begin()` is installed after
admission. `has_activity()` (`load_guard.py:1065-1079`) does inspect the
admission and cold-load locks; the busy-aware reorder does not.

**After (current control flow):** a second request can see oMLX as not busy
while the first is still waiting on the cold-load lock, skip the warm idle
Ollama reorder, and then queue. Still present at this HEAD.

**Severity:** stability / latency.

### F16 — `_sibling_workers_active` treats a lock-dir error as idle

**Where:** `load_guard.py:1285-1301`, used by the quiet-refusal path at
`:2183`.

**Before (current HEAD):**

```python
"""Another worker holds an activity flock. A lock-dir error is not activity."""

try:
    paths = list(_PROCESS_LOCK_DIR.glob("active-*.lock"))
except OSError:
    return False
```

**After (current control flow):** `d9e027f18` made `_active_elsewhere`
fail-closed (`:1266-1268`: unknown is busy). `_sibling_workers_active` still
returns False when the lock directory cannot be listed. The quiet path can
then treat the host as settled and refuse while another worker is serving.
`has_activity()` fail-closes on the same glob error (`:1072-1073`).

**Severity:** stability. The trigger is an unreadable lock directory, which
this lane did not induce.

## Per-file verdicts

- **`portal/platform/inference/router/streaming.py` — F1, F2, F3.** Reviewed
  preamble/chain lifecycle, tool-loop holdback filters, hop framing, refusal
  retry, and chain dispatch. F2 was reproduced against the repo filters.
- **`portal/platform/inference/router/handlers.py` — F4, F5, F6, F15.**
  Reviewed timed-stream wrapping, `[DONE]` forwarding, non-streaming dispatch,
  and busy-aware reorder. F5 was reproduced against
  `_forward_stream_until_done`.
- **`portal/modules/compliance/tools/compliance_mcp.py` — F9, F10.** Reviewed
  requirement/ceiling assembly, store fallback, and the NERC wrapper. Both
  findings were exercised read-only against the copied live store.
- **`portal/platform/inference/router/non_streaming.py` — F7.** Reviewed
  request-body preparation, chain hops, capacity retry, and
  `_try_non_streaming`. No other defect established.
- **`portal/platform/inference/router/tools.py` — F8.** Reviewed argument
  parse, unwrap, whitelist, and hop dispatch. F8 was reproduced against
  `_dispatch_tool_call`.
- **`portal/platform/inference/load_guard.py` — F11, F12, F13, F14, F16.**
  Reviewed admission, prefill-room reclaim, measurement helpers, activity
  locks, and the DFlash projection added in `5543dd446`. The DFlash draft is
  counted when `/admin/api/models` is readable (`:1557-1562`); callers fall
  back to `_omlx_projected_bytes` when that surface is empty.

## Blast radius

Readers of the named files include `chat_completions` and the admin
load-plan / seat-fit routes in `handlers.py`, the streaming and non-streaming
dispatch helpers, `dispatch_guarded_tool_calls`, and the compliance MCP tool
surface. `coding_task/CONTEXT_churn-review-portal-1218.md` listed no extra
readers because the brief named files rather than symbols. This review
changes none of those readers.

## Out of scope / unchanged

Seats, models, routing policy, effort, the live stack, and every file outside
the six named paths plus this review note. No tests were added or edited.

## Evidence / gates

This dispatch adds only this review note. Probe transcripts are in the
finding bodies. The live stack was read only (`GET /health`). Unit, lint,
type, complexity, and `ci_local` receipts belong in the lane report.
`./scripts/smoke_stream.sh` sends real turns and is orchestrator-owned.
