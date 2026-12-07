<!-- GENERATED FROM portal_wiki/canonical/ — edit the source unit, not this file -->

# Portal 5 Admin Guide

*Deterministic projection of 492 canonical units.*

## Architecture Overview

### Architecture invariant: bench never modifies Open WebUI or pipeline
*Source: portal/modules/security/core/__init__.py*

The bench NEVER modifies Open WebUI or the pipeline. It communicates directly with: - Ollama at :11434 for model inference (`call_theory_direct` in `__init__.py`) - MCP sandbox at :8914 for command execution (`_lab_mcp_call` dispatch in `lab.py`) - Proxmox MCP at :8927 for VM lifecycle (`_proxmox_mcp_call` in `lab.py`)

### Combined red corpus gate for detection design
*Source: portal/modules/security/core/corpus_coverage.py*

Live Portal captures and outside corpora are one detection-development input, but they prove different things. A schema-v2, episode-scoped Portal capture with scenario-specific validity and a real PCAP proves an end-to-end lab scenario. BOTS/ATT&CK-labeled corpus data broadens technique coverage; it must never be counted as proof that the corresponding Portal attack scenario ran.

### Discovery-driven loop with mechanical termination
*Source: portal/platform/wiki/migration.py*

The migration loop repeatedly calls `discover_unmigrated_docs()` and halts when the returned list is empty. The candidate set is computed at runtime as the `TIER1_DOCS` tuple unioned with any paths still present in a legacy ledger file (via `_ledger_doc_paths`); it is never chosen by hand on each run. Results are processed highest-priority first: `priority` is a git-churn count over the last 30 commits touching the file, plus a fixed boost for high-value seed docs, sorted descending.

### Fence contract: GENERATED + HUMAN-OWNED are the only valid content types
*Source: portal/platform/wiki/migration.py*

A migrated doc contains exactly two managed content types. First, `WIKI:GENERATED` blocks, delimited by an opening `&lt;!-- WIKI:GENERATED unit=&lt;id&gt; --&gt;` marker and a closing `&lt;!-- /WIKI:GENERATED --&gt;` marker, whose content is filled from the spine unit body by `render_all_generated_blocks`. The marker is placed once by hand; the renderer only replaces content between markers and never invents a location, so the inside of a generated fence is never hand-edited.

### Ollama Native Dispatch and the Engine Contract Loop
*Source: portal/platform/inference/ollama_native.py*

The pipeline speaks OpenAI end to end, but Ollama's OpenAI endpoint cannot carry the settings Portal configures (see P5-OLLAMA-V1-SAMPLING-001), so Ollama backends are answered from native `/api/chat` by `OllamaNativeTransport`, mounted on the shared httpx client in `router/lifespan.py`. It intercepts only POST `/v1/chat/completions` to a base URL the registry positively knows is an Ollama backend; oMLX, vLLM and every other URL pass through untouched.

### Orchestrated Worker Dispatch — how coding work is actually done
*Source: scripts/check_updates.py*

Coding work on Portal 5 is dispatched, not typed. Claude Code is the orchestrator — it writes the brief and the acceptance criteria, reviews the diff, and owns every commit — while worker harnesses (`opencode`, `codex`, `grok`) do the mechanical work on models that are cheaper or already paid for.

### Section-level default granularity, fact-atom only for reuse or volatility
*Source: portal/platform/wiki/adapters/seed_facts.py*

A unit maps by default to a doc section -- the chunk a human or agent thinks of as the thing they edit. Finer fact-unit decomposition is reserved for values that earn it: a value reused across more than one doc, or a value independently volatile on its own schedule, such as counts, ports, model IDs, or thresholds. Rationale is the tiebreaker between the two; the aim is the unit best for an agent to manage and easiest for a human to read.

### Spine is the single write-point for documentation
*Source: portal/platform/wiki/render.py*

The `portal_wiki/canonical/` spine stores authored knowledge. Live fact units are computed on demand through the wiki MCP and are not stored there. When a release needs managed documentation refreshed, `portal docs build` runs `render_all_generated_blocks` across the `TIER1_DOCS` set and renders the generated views.

## Components

- **AGENT_LOOP — Agent Loop (platform core)**: 9 source(s)
- **AGENT_LOOP — Consumers**: 5 source(s)
- **AGENT_LOOP — Contracts (the "key" modules implement)**: 2 source(s)
- **AGENT_LOOP — Discipline (borrowed from the Campaign Supervisor)**: 2 source(s)
- **AGENT_LOOP — Operator surface**: 1 source(s)
- **AGENT_LOOP — Record path (writing enabled, CI-gated)**: 2 source(s)
- **AGENT_LOOP — Shape**: 4 source(s)
- **ALERTS — 1. Enable notifications**: 3 source(s)
- **ALERTS — 3. Restart the pipeline**: 4 source(s)
- **ALERTS — Alert Thresholds**: 3 source(s)
- **ALERTS — Channel Priority**: 2 source(s)
- **ALERTS — Daily Summary**: 2 source(s)
- **ALERTS — Daily Usage Summary**: 3 source(s)
- **ALERTS — Email**: 3 source(s)
- **ALERTS — Enable/disable daily summary (default: true)**: 3 source(s)

---
*492 knowledge units referenced.*