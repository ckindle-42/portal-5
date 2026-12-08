# tool_preselect — query-level tool-schema preselection

**Roadmap ID:** `P5-FUT-TOOL-PRESELECT`
**Status:** built; proactive preselection is feature-flagged off by default. See
`docs/_archive_execdocs/` for the Phase 5 validation summary once it
lands; see `ROADMAP.md` for the current enable/not-ready status.

## Problem

Tool-heavy workspaces (research/browser/RAG stacks, agentic security
workspaces with MCP fanout, code+web workspaces) ship 15-25+ tool
schemas to the primary model on every turn regardless of what the
user's query actually needs. This wastes prompt tokens on turns that
obviously only need 2-3 specific tools.

## Solution

A small, fast model (the "preselector") receives the user turn plus
the request's available tool schema summaries and emits a ranked
subset of the K most relevant tool names. Only those K tools' full
schemas are sent to the primary model.

Tool schemas are narrowed at the context-fit boundary, after Portal and
client schemas have been merged. Tools named in the conversation history
remain offered. The dispatch-side whitelist (`_dispatch_tool_call`) is
unchanged.

## Integration point

```
request arrives
  -> workspace and persona tool resolution          (existing)
  -> merge Portal and client schemas                 (existing)
  -> estimate prompt at the context-fit boundary     (existing)
  -> [NEW] preselect request schemas when needed     (same ranker and threshold)
  -> model dispatch with the working set
  -> _dispatch_tool_call(call, effective_tools, ...) validates whitelist
```

This covers Portal-offered, client-supplied, and merged schemas on
streaming and non-streaming requests.

## Fallback invariant

If the preselector fails, times out, produces low-confidence output,
or produces an empty set: `preselected = effective_tools`. This
guarantees no regression on the proactive opt-in path — worst case the
feature is a no-op that adds a few ms of latency.

**Overflow recovery is the exception.** When the request already cannot fit
its window, keeping the full set is known not to work, so
`router/context_budget.py` narrows deterministically from the outcome
instead. Tools are added in this order until the next one would break the
fit: pinned tools (one the conversation already called, whose schema cannot
be dropped), then the partial ranking if the model returned one, then tools
whose name the current turn mentions, then the smallest schemas. The
`Tool preselect narrowed` log line carries the source, counts, bytes and
the `kind` (`ranked` or `deterministic:<outcome>`). A refusal is only
reached when the pinned tools plus the turn and the system prompt cannot
fit, and its text names the parts by size.

| Failure | Detection | Behavior |
|---|---|---|
| Ollama call times out (`PORTAL5_TOOL_PRESELECT_TIMEOUT_S`, default 2s; the first call of the process gets `PORTAL5_TOOL_PRESELECT_COLD_TIMEOUT_S`, default 8s, for the model load) | HTTP timeout | `fallback_timeout` |
| Unparseable output | Regex fail | `fallback_parse` |
| No valid tool numbers | Empty parse | `fallback_empty` |
| All numbers below confidence floor | Confidence check | `fallback_lowconf` |
| Primary requests tool not in preselected | dispatch-layer `tool_not_allowed` | metric increment, standard error path |
| Miss rate >5% over last 100 turns | runtime counter | auto-disable for that workspace |
| Ollama backend unavailable | connection error | `fallback_timeout` |

## Self-healing auto-disable

`state.py` tracks a per-workspace ring buffer of the last 100 outcomes.
If the miss rate (primary model asked for a filtered-out tool) exceeds
5%, the workspace is auto-disabled **in process memory only** — not
written to `config/portal.yaml`. A restart resets the flag. The
`portal5_toolpreselect_auto_disabled_total` metric is the durable
signal an operator reviews to decide whether to remove the workspace's
opt-in permanently.

## Configuration

```bash
PORTAL5_TOOL_PRESELECT=1                    # global on/off, default 0 (off)
PORTAL5_TOOL_PRESELECT_MODEL=hf.co/...      # default: see config.py DEFAULT_PRESELECT_MODEL
PORTAL5_TOOL_PRESELECT_TIMEOUT_S=2          # steady-state ranking timeout
PORTAL5_TOOL_PRESELECT_COLD_TIMEOUT_S=8     # allowance for the process's first (cold) call
```

```yaml
# config/portal.yaml, per-workspace opt-in for proactive byte-threshold narrowing:
some-workspace:
  tool_preselect:
    enabled: true          # opt-in
    k: 5                   # override the default K (see K selection below)
    confidence_floor: 0.6  # optional; below this, fall back
```

When a request already exceeds its context budget and contains tool
schemas, the same preselector runs as a fit-recovery step even without
proactive opt-in. An explicit `PORTAL5_TOOL_PRESELECT=0` or a workspace
`tool_preselect: {enabled: false}` disables that recovery too. An omitted
flag keeps proactive preselection off and permits fit recovery. The estimate
and schema byte threshold use the existing context-budget and preselector
configuration.

## K selection

- ≤5 tools total: proactive preselection is bypassed; fit recovery may rank a small set when the request otherwise exceeds its context budget.
- 6-15 tools: `K = 5` default.
- 16+ tools: `K = min(8, ceil(total * 0.4))`.

The preselector model emits an *ordered ranking*; the pipeline takes
top-K by rank (`K_plus_slack = K + 3` requested, to absorb a few
malformed lines without under-filling K). K is a pipeline-side
operational parameter, not something the model picks.

## Module layout

- `config.py` — env-var + per-workspace `tool_preselect:` resolution
- `preselector.py` — public `preselect()` interface + `PreselectOutcome`
- `prompts.py` — prompt template builder
- `parser.py` — resilient text-output parser (handles periods, parens,
  trailing tool names, comma/newline separators, preamble/postamble)
- `state.py` — per-workspace miss-rate ring buffer + auto-disable
- `metrics.py` — public `record_*` functions (collectors declared in
  `router/metrics.py`, the sole CollectorRegistry owner)

## Validation

`live/benchmarks/tool_preselect/` — golden-set-based recall/precision
bench comparing the two candidate models, plus an A/B regression
runner. See that directory's own docs for how to run them and what the
success criteria are.

## Explicit non-scope

This module does not proactively preselect catalogs without the existing
two-level opt-in and does not promote either candidate preselector model
into Portal's general fleet (`model_hint` catalog). Fit recovery uses the
already configured preselector model.
