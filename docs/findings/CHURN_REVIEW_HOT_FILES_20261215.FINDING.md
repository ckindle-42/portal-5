# Churn review — the six hottest files, 2026-11-23 → 2026-12-15

Brief: `coding_task/generated/gen-churn-review-portal-5-f66bcc64.md` (generated 2026-12-14T14:13:53Z).
Base: `ac5d95b81`. Method: static read of the six named files at HEAD, plus the immediate
readers/writers needed to judge each finding (`tool_registry.py`, `parallel_seat.py`,
`concurrency.py`, `repository.py`, `addressing.py`, `provenance.py`). No code was changed —
the brief asks for the defect list and the orchestrator owns the fix/verdict. No live stack,
model call or Splunk search was used.

Severity is about consequence if the path is reached, not how often it is reached.
"Verified" means the code path was read end to end or exercised; "reasoned" means the
conclusion follows from the read code but was not run.

## Summary

| File | Findings |
|---|---|
| `portal/platform/inference/router/streaming.py` | 2 (1 low-medium, 1 low) |
| `portal/platform/inference/router/handlers.py` | 3 (1 medium, 2 low) |
| `portal/platform/inference/router/non_streaming.py` | clean (2 informational observations) |
| `portal/platform/inference/router/tools.py` | 3 (2 medium, 1 low) |
| `portal/platform/inference/load_guard.py` | 3 (1 medium, 2 low) |
| `portal/modules/compliance/tools/compliance_mcp.py` | 5 (1 medium-high, 2 medium, 2 low) |

---

## streaming.py

### S1 — a completed turn that wrote no output never releases the parallel-seat twin (low-medium, verified)

`streaming.py:3667-3675`

Before:

```python
    if not stream_failed and _output_sent:
        # N-30: salient memory write-back ...
        schedule_writeback(workspace_id, body.get("messages", []), get_correlation_id())
        await release_omlx_fallback(backend, workspace_id)
```

`release_omlx_fallback` is housekeeping, not write-back: it drops an idle Ollama twin after an
oMLX answer (`parallel_seat.release_fallback_copy`, `parallel_seat.py:152`). Gating it on
`_output_sent` skips it for a completed turn that emitted no output — reachable through
`_stream_with_chain`, which ends an empty primary hop with only `data: [DONE]`
(`streaming.py:2999-3003`); `_chunk_has_output` correctly does not count the role preamble.
The twin then stays resident until the next admission or reclaim pass.

Proposed:

```python
    if not stream_failed:
        if _output_sent:
            schedule_writeback(workspace_id, body.get("messages", []), get_correlation_id())
        await release_omlx_fallback(backend, workspace_id)
```

### S2 — `previous_failed` can never be true (low, verified)

`streaming.py:2996` and `streaming.py:3117`

Before:

```python
        previous_failed = hop0.error is not None
        for hop_idx, hop_cfg in enumerate(_chain):
            prior_text = collected[-1]
            if not prior_text and not previous_failed:
                # previous hop produced nothing — abort chain, emit [DONE]
```

`_hop_stop_frames` (`streaming.py:2877-2896`) returns `[]` only when `hop.error is None`; every
error branch returns a non-empty list. In both places the caller returns immediately when
`_stop` is non-empty (`streaming.py:2989-2993`, `3112-3116`), so `previous_failed` is always
`False` at its two uses. The clause reads as "continue after a failed hop", which the chain
cannot do by design; a reader will debug a branch that does not exist.

Proposed: delete `previous_failed` and use `if not prior_text:`. If continuing after a failed
intermediate hop is actually wanted, `_hop_stop_frames` has to change first — not this flag.

---

## handlers.py

### H1 — the compliance reacquire loses the caller's API key on `/v1/messages` (medium, verified by read)

`handlers.py:1906-1910`; synthetic request built at `handlers.py:2229-2238`

Before:

```python
                await slot.reacquire(
                    request.headers.get("authorization", "").removeprefix("Bearer ").strip(),
                    no_answer.user_id(request.headers),
                    workspace_id,
                )
```

`chat_completions` acquires the API-key tier from its `authorization` argument
(`handlers.py:1992-1993`), which `anthropic_messages` supplies from `x-api-key`
(`handlers.py:2211`). But `anthropic_messages` builds `inner_request` with only
`content-type` (`handlers.py:2231-2236`), so `request.headers.get("authorization")` is empty
on that path. When a code-owned compliance judgment/conversation turn returns no answer, the
slot is released (`handlers.py:1898`) and then reacquired: the real key's semaphore is
decremented and an empty-string key's semaphore is taken instead. All affected Anthropic
requests then share that one bucket, and per-key concurrency accounting undercounts for the
rest of the turn. The user tier has the same header source for both acquisition and reacquire,
so it is consistently anonymous for `/v1/messages` (a separate, pre-existing limitation).

Proposed: pass the resolved key into `_maybe_dispatch_compliance_judgment` (it already receives
`request`; add `raw_key`/`user_id` from `chat_completions`'s locals) and reacquire with them.
Minimum version: capture `_api_key_raw` and pass it down instead of re-deriving from headers.

### H2 — usage detection is a raw substring, so content can suppress the promised usage frame (low, verified)

`handlers.py:326-329`

Before:

```python
    async for chunk in source_iter:
        raw = chunk.encode() if isinstance(chunk, str) else bytes(chunk)
        if b'"usage"' in raw:
            seen["usage"] = True
```

`_closing_frames` only emits the pipeline's zero-usage frame when `seen["usage"]` is false
(`handlers.py:266-268`). Any answer or tool-result frame whose text contains the seven bytes
`"usage"` (e.g. explaining a JSON schema, or a tool echoing usage statistics) sets the flag and
the client that asked for `stream_options.include_usage` receives no final usage frame.
streaming.py already does this correctly by parsing the frame (`_frame_usage`,
`streaming.py:673-682`).

Proposed: reuse a parsed check:

```python
        if stream_usage_requested(body) and _frame_has_usage(raw):
            seen["usage"] = True
```

with a small helper that parses `data:` payloads (or import `_frame_usage` from streaming).

### H3 — a multi-Part conversation question is answered from one Part (low, verified)

`handlers.py:1914-1921`

Before:

```python
    else:
        ref = refs[0] if refs else ""
        answer = await cancel_on_disconnect(
            request,
            _dispatch_code_owned_compliance_conversation(question, ref, workspace_id),
            "compliance_reading",
        )
        answers.append(answer or "ABSTAIN — ...")
```

The judgment branch loops over every `_named_part_addresses(question)` (`1900-1913`), but the
conversation branch reads only the first. A question naming `CIP-007-6 R2 Part 2.2` and
`CIP-007-6 R3 Part 3.1` gets an evidence packet scoped to Part 2.2 only, and the answer text is
returned as though it covered the question. The classifier is what decides judgment vs
conversation (`_COMPLIANCE_JUDGMENT_INTENT_SYSTEM` deliberately routes "explain/compare" to
conversation), so comparison questions are exactly the ones that hit this path.

Proposed: loop the conversation dispatch over `refs` (as the judgment branch does) and join the
answers, or pass the full set into the packet builder so `_build_evidence_packet` scopes all
parts.

---

## non_streaming.py

**Clean verdict** for correctness on the reviewed paths: first-hop POST, empty/toolless
retries, the tool loop, owed-document retry, client-owned settlement, the capacity retry and
timeout retry all preserve their invariants on inspection (results stay in call order,
`tried` is recorded before a candidate can be retried, `ContextOverflowError` does not pin a
backend, and a token-limited reply is never routed through a tool loop).

Two informational observations, neither a correctness defect:

- `non_streaming.py:1616-1630`: the owed-document hop does not reset `model_started`, so
  `_finalize_ns_response` reports the synthesis + owed time as one model interval. Timing only.
- `non_streaming.py:404-415`: a chain hop rebuilds only `_ENGINE_SPECIFIC_KEYS` via
  `resolve_hop_target`; other primary-request knobs (`response_format`, `stop`) travel to the
  hop. Not observed to hurt, but it is not a per-hop body.

---

## tools.py

### T1 — an explicit tool request can send `tool_choice: "required"` with no tools (medium, reasoned)

`tools.py:934-954`; `tool_registry.get_openai_tools` skips unknown/tool-cool-down names
(`portal/platform/inference/tool_registry.py:577-600`)

Before:

```python
    if required_tools:
        req_body["tool_choice"] = "required"
        ...
    tools_array = tool_registry.get_openai_tools(offer_tools)
    ...
    if not tools_array:
        return False
```

`required_tools` is chosen from the configured tool list, not from what the registry actually
holds. When the documents MCP is down (or the only selected tool is in cool-down),
`tools_array` is empty, the function returns `False` — but `tool_choice` is already
`"required"` and no `tools` key was written. Both callers then post that body: streaming takes
the no-tools path (`_select_stream_fn` → `_stream_with_preamble`) and non-streaming sends it
through `_post_fitted`. A well-formed engine rejects `tool_choice: "required"` with no tools,
turning "create a Word document" into a backend 4xx instead of a text answer. The same request
with a partial registry (`1 of 2` tools available) is fine, which makes this intermittent.

Proposed:

```python
tools_array = tool_registry.get_openai_tools(offer_tools)
...
if not tools_array:
    req_body.pop("tool_choice", None)  # never send "required" with no tools
    return False
if required_tools:
    req_body["tool_choice"] = "required"
```

(moving the assignment after the empty check, or clearing it in the early-return).

### T2 — `_dispatch_tool_call` documents "Never raises" but re-raises, and a raising call strands its siblings (medium, verified)

`tools.py:566-570` (contract) vs `tools.py:684-695` (code); `tools.py:829-832` (`gather`)

Before:

```python
    The single chokepoint ... **Never raises** — every failure path returns a
    ``tool``-role message with an ``{"error": "..."}`` payload ...
```

```python
    except Exception as exc:
        ...
        trace_note(portal_timings=add_tool_time(elapsed))
        raise
```

`_dispatch_fresh_concurrent` submits every non-repeat call as a task and awaits
`asyncio.gather(*tasks)` without `return_exceptions`. When one dispatch raises (the registry
dispatch path is the one that can), `gather` propagates immediately and the sibling tasks keep
running with their results discarded and unawaited; `_handle_hop_tool_calls` then propagates
out of the streaming generator. The tool loop's design (keep the SSE stream alive across tool
failures) depends on the "never raises" contract the docstring states.

Proposed: return the error as the fourth `tool`-role message (matching the JSON-parse and
whitelist paths) and let the model see it; keep the trace span. If raising is intended, then
update the docstring and cancel/await the sibling tasks in `_dispatch_fresh_concurrent`
(`return_exceptions=True` plus explicit cancellation) — but the first option is the one the
callers are written for.

### T3 — `zip(..., strict=False)` silently drops carry receipts (low, reasoned)

`tools.py:135`

Before:

```python
    for call, result in zip(tool_calls, results, strict=False):
```

Everywhere else in this file the calls/results alignment is asserted (`strict=True` at
`tools.py:845`, `898`). Here a divergence would silently truncate the receipts the user sees.
The invariant holds today, so this is a latent diagnostic gap, not a live bug.

Proposed: `strict=True` (raises on a real bug) or a comment naming why divergence is legal.

---

## load_guard.py

### L1 — `reclaim_idle_memory` unloads every idle resident when the oMLX status read fails (medium, verified)

`load_guard.py:3925-3948`

Before:

```python
                capacity = await self._headroom(client)
                idle = self._ollama_idle(resident)
                if capacity is None:
                    requested = await self._free_ollama(
                        client,
                        ollama_base,
                        resident,
                        recent_shield_s=_JOB_RECLAIM_RECENT_S,
                    )
```

`_free_ollama` frees until `want` is covered; with `want=None` it never breaks
(`load_guard.py:1888-1890`). The documented contract (`handlers.py:691-698`) is
"`{"need_gib": <float>}` unloads up to that many GiB" — on the status-unreadable path this
evicts every unprotected idle Ollama resident for a 1 GiB request. The capacity-known path
dues so correctly (`_free_idle_memory(..., need, ...)`).

Proposed: `want=need` on the `capacity is None` branch.

### L2 — fire-and-forget release task has no strong reference (medium-low, reasoned)

`load_guard.py:2787` and `load_guard.py:3652`

Before:

```python
        done = (
            self._release_resident_and_yield(engine, base, model, release)
            if defer_yield
            else self._release_when_resident(engine, base, model, release)
        )
        asyncio.get_running_loop().create_task(done)
```

Python's `asyncio` keeps only a weak reference to tasks; the documented pattern is to retain
one. The returned `release` covers the request path (all in-tree callers call it in `finally`
— `lifespan.py:201-211`, `406-418`, `ollama_native.py:638-696`, `ollama_passthrough.py:279`,
`preselector.py:210`), with one exception: `lifespan.py:425` discards `admit_omlx`'s return, so
the resident-release task is the *only* releaser of that cold-load lock. If that task is
collected before it runs, the `asyncio.Lock` and `cold-load.lock` flock stay held and every
later cold load waits out its full `X-Portal-Load-Wait` and refuses.

Proposed: retain both tasks in a set with `add_done_callback(discard)`, and/or have
`lifespan.py:425` hold and finally-call the returned release as the other call sites do.

### L3 — an admin model entry without `id` aborts the free silently (low, reasoned)

`load_guard.py:1641-1652`

Before:

```python
        idle = [
            m
            for m in models
            if m.get("loaded")
            and not m.get("pinned")
            and not m.get("is_loading")
            and m["id"] not in exclude
```

`m["id"]` raises `KeyError` for a malformed `/admin/api/models` row; `_free_omlx` catches all
exceptions and returns "nothing freed" (`load_guard.py:1849-1851`), so the admission loop sees
only "no memory available" and can refuse without naming the real cause.

Proposed: `mid = str(m.get("id") or "")`, skip when empty, and use `mid` in the predicate.

---

## compliance_mcp.py

### C1 — `/tools/compliance_ask` cannot run: `ctx` is a required injected parameter (medium-high, verified by read)

`compliance_mcp.py:2857-2858` (signature), `compliance_mcp.py:3388` (registration),
`compliance_mcp.py:3458` and `3475-3477` (dispatch)

Before:

```python
@mcp.tool()
def compliance_ask(
    ...
    *,
    ctx: Context[Any, Any],
) -> dict[str, Any]:
```

```python
_DISPATCH: dict[str, Callable[..., Any]] = { ..., "compliance_ask": compliance_ask, ... }
```

```python
    args = body.get("arguments", body) if isinstance(body, dict) else {}
    ...
    future = asyncio.get_running_loop().run_in_executor(
        None, functools.partial(context.run, fn, **args)
    )
```

The native MCP path injects `ctx` by parameter name; the custom REST route passes JSON
arguments only, so `fn(**args)` raises `TypeError: compliance_ask() missing 1 required
keyword-only argument: 'ctx'` — caught by the `except TypeError` at `3496` and returned as
HTTP 400 "bad params". The tool is listed in `_DISPATCH` and in `TOOLS_MANIFEST`, so the REST
surface advertises a tool it can never serve.

Proposed: register a thin REST wrapper whose `ctx` is optional (`ctx=None`), and have
`report_progress` no-op when `ctx is None`; keep the native `@mcp.tool` signature unchanged.
Alternatively drop `compliance_ask` from `_DISPATCH` and document the native-only surface.

### C2 — progress reporting raises on the REST executor thread (medium, experimentally verified)

`compliance_mcp.py:2900-2901`; executor at `3475-3477`

Before:

```python
        def report_progress(progress: float, total: float, message: str) -> None:
            anyio.from_thread.run(ctx.report_progress, progress, total, message)
```

`anyio.from_thread.run` requires an AnyIO worker thread (the native MCP path uses
`anyio.to_thread.run_sync`, `mcp/server/mcpserver/resolve.py:556`). `invoke_tool` uses
`loop.run_in_executor`, which is a plain thread. Exercised here with the repo's own anyio:

```text
run_in_executor: NoEventLoopError: Not running inside an AnyIO worker thread, and no event loop token was provided
anyio thread: ok
```

`compliance_ask`'s broad `except Exception` (`2938`) then returns `{"error": ...}`, so a curated
requirement read on the REST route fails outright the first time `report_progress` is called.

Proposed: the same `ctx is None` guard as C1 (`report_progress` becomes a no-op on the REST
path), or call the sync tool through `anyio.to_thread.run_sync` in `invoke_tool` if the
disconnect polling can be preserved.

### C3 — a tool-internal `TypeError` is reported as a caller parameter error (medium, verified)

`compliance_mcp.py:3485-3497`

Before:

```python
        result = future.result()
        return JSONResponse(result)
    except _cancellation.TurnCancelled as e:
        ...
    except TypeError as e:
        return JSONResponse({"error": f"bad params: {e}"}, status_code=400)
```

`future.result()` re-raises anything the tool raised. A `TypeError` from inside a tool
implementation (a real defect, e.g. a bad call in `compliance_requirement`) is classified as
HTTP 400 "bad params", blaming the caller and hiding the bug from the operator. Caller-side
binding errors and tool-side TypeErrors are not distinguishable at this point.

Proposed: bind against the signature before submitting
(`inspect.signature(fn).bind(**args)` → 400 on `TypeError`) and let `future.result()` surface
anything else as a 500 (or the tool's own error payload). At minimum, include the traceback
location in the 400 body so a tool-side bug is visible.

### C4 — three tools never close their `Repository()` (low, verified)

`compliance_mcp.py:280`, `1418`, `1484`

Before:

```python
        reg = Register.load()
        repo = Repository()
        conn = repo._conn
```

`compliance_requirement`, `compliance_sources` and `compliance_trace` open a `Repository`
(`sqlite3` connection, `repository.py:104-120`) and have no `finally: repo.close()`, while
every `_repo()` tool does (`compliance_search:1761`, `compliance_read:1955`,
`compliance_conflicts:1987`, …). CPython's refcount closes the connection at function exit in
practice, but the store's own lifecycle contract is explicit, and a long traceback frame or a
future alternative interpreter would keep the handle.

Proposed: wrap each in `try/finally` and call `repo.close()`, matching the rest of the file.

### C5 — `compliance_read` can exceed the caller's ceiling (low, verified)

`compliance_mcp.py:1918`, `1929-1936`

Before:

```python
        remaining_chars = max(500, int(max_chars))
        ...
            text, note = _clip(entry.get("text", ""), remaining_chars)
            remaining_chars = max(0, remaining_chars - len(text))
            units.append({..., "text": _with_cite_header(entry, text), ...})
```

Two effects: a caller ceiling below 500 is silently raised to 500, and the `[cite …]` header
prepended by `_with_cite_header` (`addressing.py:77-89`) is not charged to the budget, so a
multi-unit read exceeds `max_chars` by one header per unit while the payload says
`max_chars`. The tool's docstring states `max_chars` is the per-call ceiling.

Proposed: `remaining_chars = max(0, int(max_chars))`; build the header first and clip the body
to `remaining - len(header)`, charging the whole unit.

### C6 (informational) — `compliance_links` accepts a negative `max_edges`

`compliance_mcp.py:1991-2013`: `edges[:max_edges]` with a negative value drops from the end
and reports `omitted_edges: 1`, which is not a truncation the caller asked for. Validate
`max_edges >= 0` (or the default) before slicing. Low.

---

## Gates (run at this tree)

Docs-only change: one added file under `docs/findings/`, all Markdown. No `.py` line
changed, so the test-line and complexity totals are the base tree's.

- `uv run pytest tests/unit/ -q` → `184 passed, 1 skipped in 27.43s`
- `uv run ruff check .` → `All checks passed!`
- `uv run ruff format --check .` → `3308 files already formatted`
- `uv run python3 scripts/complexity_report.py --test-budget` → `OK — test ratio 2.45%
  (11,063 test / 451,065 tracked .py lines), ratchet 5.00%, cap 5.00%`
- `uv run python3 scripts/complexity_report.py --gate` → `GATE OK` for all five gated
  totals (`data_lines 6,844 <= 13,370`, `god_lines 61,231 <= 71,202`,
  `unwired_scripts 23 <= 25`, `identical_pairs 0 <= 0`,
  `committed_blob_bytes 2,477,186 <= 2,601,046`).
- `bash scripts/ci_local.sh` → `== ci-local: PASS — safe to push ==`, `CI_EXIT=0`; its
  pytest tail: `184 passed, 3 skipped in 5.96s`. `git diff config/complexity_budget.yaml`
  printed nothing (the `--lower-ratchet` pass changed the ratchet file not at all).
- `diff_lint.py <worktree> --brief gen-churn-review-portal-5-f66bcc64.md` → `DIFFLINT_EXIT=0`.

The dispatch prompt recorded `test_lines=10408` (2.30%); the repo's own gate at this tree
reports `11,063` (2.45%). No test file was touched by this lane (`git status` shows one
`.md`), so that delta predates the lane; the gate's own number is the one quoted above and
is under the 5% cap.

`./scripts/smoke_stream.sh` was not run: no streaming code changed (docs-only lane), and the
WORKER_CONTRACT reserves live-stream smoke runs to the orchestrator.

## What is unproven

- Every finding is a static read (C2 additionally exercised with the repo's anyio); none was
  reproduced against the live Pipeline, MCP fleet or review store. Severity is reasoned.
- H1's reachability assumes an `/v1/messages` caller routed to `auto-compliance`; the code
  path is real but the traffic was not observed.
- T1's backend 4xx depends on the engine enforcing `tool_choice: required` without `tools`;
  oMLX and Ollama were not asked. The body is malformed by the OpenAI schema either way.
- L2's leak requires the unreferenced task to be collected before it runs; CPython usually
  keeps it alive through its timer handle, so this is a latent failure, not an observed one.
- No new tests were added (operator rule). Behaviour is not changed by this report.

## Suggested order for the orchestrator

1. C1/C2 (REST surface is outright broken for `compliance_ask`), then C3 (misclassification).
2. T1 (`tool_choice` without tools) and T2 (tool-loop error contract) — both are on the user
   answer path.
3. H1 (API-key accounting on `/v1/messages`) and H3 (multi-Part conversation scope).
4. L1 (over-eviction on a stale status read) — the only finding that changes host memory
   behaviour, so it wants a live before/after.
5. The low items (S1-S2, H2, T3, L2-L3, C4-C6) can ride with whichever fix lands first.
