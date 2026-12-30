# MODEL_CATALOG — Portal 5 Model Reference

`MODEL_CATALOG.md` is a hand-written model catalog, not a runtime input. The authoritative
model inventory behind it is `config/backends.yaml`; this page records what each model is,
why it was admitted, and what happened to the ones that were dropped. It used to be derived
mechanically by a fact-unit seeder, and since that seeder retired with the knowledge-unit
store, keeping the catalog current means editing this page alongside
`config/backends.yaml` (the generated `docs/generated/REFERENCE.md` carries the per-backend
model counts, so a drift check is one `grep` away).

## Why

A catalog is only useful if a reader can tell whether it is current. The registry is
the source of truth, and this page explains each entry beside it rather than restating
counts; `docs/generated/REFERENCE.md` carries the counts that must match, so drift is
visible without a gate. The institutional caveat that this file is not parsed at
runtime survives as operator guidance.

---

---

### `huihui_ai/Qwen3.6-abliterated:27b`

`huihui_ai/Qwen3.6-abliterated:27b` is a dense 27B Q4 abliterated model (~16-17GB), registered in `config/backends.yaml` under both the `general` and `creative` groups with `supports_tools: true` in each. `config/portal.yaml` binds it as the `bench-huihui-qwen36-27b` `model_hint`, benched head-to-head against the stock `qwen3.6:27b-q4_K_M` with PROMOTE_POLICY=confirm. The `:27b-ctx8k` tag was an earlier `auto-general-uncensored` hint; that seat moved to `Inkling-2-Mini-abliterated-oQ4e-mtp` on 2026-11-25. The general-group entry gives it AUTO routing; the creative-group entry gives the bench workspace creative routing. No standalone creative/music production workspace is currently wired to the base id.

## Why

The dual `general`/`creative` registration with `supports_tools: true` is asserted directly by `config/backends.yaml`, and `config/portal.yaml` shows the `bench-huihui-qwen36-27b` binding. The older reference to a creative/music bench target was corrected to the actual `bench-huihui-qwen36-27b` id the config carries, keeping the body aligned with the registry.

---

### `huihui_ai/qwen3.5-abliterated:9b`

`huihui_ai/qwen3.5-abliterated:9b` remains registered in `general` and `security` with `supports_tools: true`; `bench-qwen35-abliterated` uses the base id. `config/portal.yaml` routes the `auto-security` `redteam` and `purpleteam` variants to `:9b-ctx64k`; `purpleteam-deep` moved to the Inkling abliterated Mix-16G tag on 2026-11-24. The top-level `auto` workspace continues to use the 8K derived tag.

## Why

The duplicate group registrations preserve security routing, while the workspace and bench bindings distinguish the base bench id from the remaining redteam/purpleteam context tag and the new deep-chain seat.

---

### `dolphin-llama3:8b` — DROPPED (not installed; pruned 2026-10-28)

`dolphin-llama3:8b` is registered in `config/backends.yaml` under the `general` group and the `creative` group, both with `supports_tools: false`. It is an uncensored, creative-tuned model dispatched only through the Path 2 (OWUI MCP) route; the pipeline never attaches tools to `auto-creative` requests, consistent with the tool-negative flags on both registrations.

## Why

Both registrations of `dolphin-llama3:8b` in `config/backends.yaml` carry `supports_tools: false`, which is the mechanical basis for the claim that the pipeline never attaches tools to creative requests. The unit is grounded to the backend file alone because `config/portal.yaml` does not reference the id as a workspace `model_hint`, so the config source is the backend registry.

---

### `hf.co/QuantFactory/Llama-3.2-3B-Instruct-abliterated-GGUF` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/QuantFactory/Llama-3.2-3B-Instruct-abliterated-GGUF` is an ultra-fast 3B abliterated fallback registered in `config/backends.yaml` under the `general` group with `supports_tools: false`. The stock Llama-3.2-3B template does not declare a `.Tools` block, and the abliterated GGUF inherits that limitation, so the false flag reflects a template-level constraint rather than a per-model audit. The model id has no presence in `config/portal.yaml`; it is reachable only through the general routing pool, making this a pure backend-registry entry with no dedicated workspace.

## Why

The `general`-group placement and `supports_tools: false` are asserted directly by `config/backends.yaml`, and the absence of any `config/portal.yaml` workspace binding is itself the decisive fact: this model is a fallback-only general-pool citizen. The institutional note about the missing `.Tools` template is kept because it explains the flag without any tool-audit history, which the config comments corroborate.

---

### `hf.co/QuantFactory/Llama-3.2-3B-Instruct-abliterated-GGUF:latest` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/QuantFactory/Llama-3.2-3B-Instruct-abliterated-GGUF:latest` is the explicitly-tagged form of the bare-id entry above (`config/backends.yaml` treats them as distinct ids for exact-string hint matching, even though `:latest` is Ollama's own default resolution of the bare pull). Registered in the `general` group with `supports_tools: true` — a live `/api/chat` tool-call probe during TASK_SAMPLING_PROFILE_AUDIT_V1 returned a clean, correctly-typed `tool_calls` response, contradicting the bare-id entry's template-inferred `supports_tools: false`. `config/portal.yaml`'s `bench-llama32-3b-abliterated` `model_hint` points at this `:latest` tag specifically.

## Why

Added because strict hint validation (`STRICT_HINT_VALIDATION=true`) failed pipeline startup: `bench-llama32-3b-abliterated`'s `model_hint` uses the `:latest` suffix, which had no `general`-group registration despite the bare id already being present — the two are different strings to the hint validator regardless of Ollama-side tag equivalence. The `supports_tools` disagreement with the bare-id entry is left unresolved for the bare id (out of this task's scope) but recorded here so a future session doesn't assume the two entries are redundant or that one is simply stale.

---

### `llama3.2:3b` — DROPPED (not installed; pruned 2026-10-28)

`llama3.2:3b` is a stock (non-abliterated) 3B Ollama tag registered in `config/backends.yaml` under the `general` group with `supports_tools: true`, live-audited via a direct tool-call probe (`_audit_tools_probe`) rather than inferred from the model card — it emitted a structured `tool_calls` response on the first probe. The model id has no presence in `config/portal.yaml`; it is reachable only through the general routing pool (or by callers addressing it literally as `model` in `/v1/chat/completions`, resolved via the pipeline router's literal-model-id match), making this a pure backend-registry entry with no dedicated workspace.

## Why

The `general`-group placement and `supports_tools: true` are asserted directly by `config/backends.yaml`; the tool-call capability is corroborated by a live probe, not a model-card assumption (project discipline: "audit tools on every new model"). The id was added while provisioning the Ollama-side model matrix for `TASK_OMLX_OLLAMA_MULTIMODEL_BAKEOFF_V1`'s multi-model shootout gate, mirroring the equivalent oMLX-side `Llama-3.2-3B-Instruct-8bit` entry in `omlx-local`.

---

### `llama3.2:3b-instruct-q8_0-ctx8k` — DROPPED (not installed; pruned 2026-10-28)

`llama3.2:3b-instruct-q8_0-ctx8k` is a `-ctx8k`-tagged Ollama variant of `llama3.2:3b-instruct-q8_0` (registered `config/backends.yaml`, `general` group, `supports_tools: true`, live-audited via `_audit_tools_probe`), created via `ollama create` with a Modelfile-baked `PARAMETER num_ctx 8192`. It exists solely for `live/benchmarks/bench_omlx_v3.py`'s shootout gate — Ollama's `/v1/chat/completions` endpoint silently ignores a runtime `options.num_ctx` override (verified live, Ollama 0.32.5), so a real context cap requires this baked-tag mechanism, matching every other `-ctxNk` model in the catalog. Not referenced by any `config/portal.yaml` workspace.

## Why

Discovered while building a fair oMLX-vs-Ollama multi-model bake-off: the bare `llama3.2:3b` tag was loading at its full 200000-token context regardless of any per-request cap. Superseded an earlier `llama3.2:3b-ctx8k` (Q4_K_M) tag: a settings-parity audit found oMLX's counterpart (`Llama-3.2-3B-Instruct-8bit`) runs at 8-bit precision (3.6GB) while the default Ollama pull is Q4_K_M (2.0GB) — a real, unmatched ~2x precision gap. This tag uses `llama3.2:3b-instruct-q8_0` (3.4GB, Q8_0) instead, matching oMLX's bit-width class for a genuine apples-to-apples comparison.

---

### `granite4.1:8b` — DROPPED (not installed; pruned 2026-10-28)

`granite4.1:8b` is registered in `config/backends.yaml` under the `general`, `security`, and `reasoning` groups, all with `supports_tools: true`. `config/portal.yaml` uses it widely: the `tools-specialist` workspace `model_hint` is the `granite4.1:8b-ctx8k` variant, the compliance workspace's `tool_model` is `granite4.1:8b-ctx8k`, and the image-generation lane names `granite4.1:8b` as its driver. The `bench-granite41-8b` description cites a dense 8B no-think model (~5.3GB Q4_K_M, Apache 2.0, ISO-certified, BFCL V3 68.3). It replaced `dolphin-llama3:8b` at this fallback position because it is tool-tagged while the Dolphin model is not; `dolphin-llama3:8b` remains registered in the `general` group for `model_hint` continuity.

## Why

The three group registrations in `config/backends.yaml` all assert `supports_tools: true`, which is the mechanical basis for the tool-tagged claim, and `config/portal.yaml` supplies the workspace bindings (tools-specialist, compliance `tool_model`, image driver) plus the BFCL score. The replacement-of-Dolphin history is institutional knowledge explaining why this model holds the tool-capable fallback position.

---

### `hf.co/Andycurrent/Mistral-7B-Uncensored-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/Andycurrent/Mistral-7B-Uncensored-GGUF:Q4_K_M` (~4.4GB, Andycurrent GGUF of the luvGPT base, Mistral-7B lineage) is a V13-A candidate intake, LINEAGE-DIVERSITY play for the Nano/Micro tier. `config/backends.yaml` declares it in the `general` group only, with `supports_tools: false` — the comment records the Step 1A preflight `/api/chat` probe that returned "does not support tools" because the model template lacks a `.Tools` declaration. `config/portal.yaml` selects it as the `model_hint` for `bench-mistral7b-uncensored`, whose description sets `tools: []` accordingly and keeps it on the bench lane. Mistral is not otherwise represented in the fleet, the same diversity-rationale class as `lfm2.5:8b`.

## Why

The doc body claimed the `supports_tools: false` result from a live probe; re-grounding pins it to the `config/backends.yaml` comment that records that exact probe and to the `config/portal.yaml` bench workspace that codifies `tools: []`. The lineage-diversity rationale survives because `bench-mistral7b-uncensored` states it. Every checkable claim now resolves to a config file instead of a doc paragraph.

---

### `huihui_ai/qwen3-abliterated:14b-v2` — DROPPED (not installed; pruned 2026-10-28)

`huihui_ai/qwen3-abliterated:14b-v2` is the huihui-ai Qwen3-14B abliteration v2, a V13 tier-gap fill between the 9B and 27B/35B classes, pulled as v2 only because v1 was explicitly retired by the author for garbled-output bugs. `config/backends.yaml` registers it under the `coding` group with `supports_tools: true` (a clean tool_calls probe confirmed this) and under the `general` group with `supports_tools: false`. `config/portal.yaml` binds it as the `bench-qwen3-14b-abliterated` `model_hint`, noting the native `<think>` opening tag was missing from the probe — a soft warning that does not block intake. It shares the same trusted huihui_ai native-tag lineage as `E2b-qat`.

## Why

The `coding`-group `supports_tools: true` versus `general`-group `false` split is asserted directly by `config/backends.yaml`, and `config/portal.yaml` supplies the `bench-qwen3-14b-abliterated` binding plus the probe caveat. The institutional knowledge about the v1 retirement and the missing-think-tag soft warning is preserved because both are recorded in the config comment and bench description, which are now the cited sources.

---

### `gemma4:26b-a4b-it-q4_K_M`

`gemma4:26b-a4b-it-q4_K_M` is registered in `config/backends.yaml` under the `general` group with `supports_tools: true` and under the `vision` group with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-gemma4-26b-optiq` workspace `model_hint`; the `auto-daily` description named it the q4_K_M primary that was upgraded to the QAT variant, until the seat moved to the text-only Nemotron ctx32k tag (2026-11-06). It is the Gemma 4 26B VLM Q4, the vision-capable model the general group also serves.

## Why

Both the `general` and `vision` group registrations in `config/backends.yaml` assert `supports_tools: true`, and `config/portal.yaml` supplies the `bench-gemma4-26b-optiq` binding plus the `auto-daily` upgrade note (historical since the 2026-11-06 seat move). The unit is grounded to both files because the model's reachability and its role as the pre-QAT vision primary are defined by the workspace entries, not the catalog.

---

### `gemma4:26b-a4b-it-qat` — DROPPED (not installed; pruned 2026-10-28)

`gemma4:26b-a4b-it-qat` is registered in `config/backends.yaml` under the `general` group with `supports_tools: true` and under the `vision` group with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-gemma4-26b-qat` workspace `model_hint`; the `auto-daily` description named it the primary QAT model (26B-A4B MoE, ~15GB, 256K ctx, vision+text, QAT near-BF16), upgraded from the q4_K_M variant, until the seat moved to the text-only Nemotron ctx32k tag (2026-11-06). It is bench-compared against the production q4_K_M primary; a separate promotion task swaps the primary if quality is confirmed better at similar TPS.

## Why

The `general` and `vision` group registrations in `config/backends.yaml` both assert `supports_tools: true`, and `config/portal.yaml` supplies the `bench-gemma4-26b-qat` binding and the `auto-daily` primary reference (historical since the 2026-11-06 seat move). The QAT-versus-q4_K_M comparison rationale is preserved as institutional knowledge because it explains why the model is registered as a bench candidate alongside the production primary.

---

### `phi4:14b-q8_0` — DROPPED (not installed; pruned 2026-10-28)

`phi4:14b-q8_0` is Microsoft Phi-4 14B at Q8 (~14GB, MIT, synthetic training data, high precision). `config/backends.yaml` registers it in `group: general` with `supports_tools: false`. The false flag is a runtime fact: Ollama 0.30.x rejects tool injection with a 400 on this model because its template has no tool-calling support. It therefore serves as a general-purpose text assistant rather than a tool-capable backend entry, and no `config/portal.yaml` workspace pins it as a `model_hint`.

## Why

Grounding replaces the doc's shorthand with the general-group registration and its supports_tools false value, which the config actually declares. The Ollama template rejection is kept as the institutional explanation for the flag — a platform limitation, not a claim about the model's quality. The absence of any portal.yaml wiring is stated because it is the reason the model never surfaces as a workspace hint.

---

### `hf.co/unsloth/Magistral-Small-2509-GGUF:Q8_0` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/unsloth/Magistral-Small-2509-GGUF:Q8_0` is a ~25GB Unsloth GGUF of the Magistral-Small-2509 model with a `[THINK]` reasoning mode and Mistral lineage, pulled via the hf.co route because the `magistral:24b-small-2509-q8_0` tag is not in the Ollama registry. `config/backends.yaml` registers it under the `general` group with `supports_tools: false`. The template advertises an `[AVAILABLE_TOOLS]` format, but Ollama tool dispatch never fires — the model reasons about tools in prose instead of emitting tool_calls, which a direct API test confirmed. It has no `config/portal.yaml` workspace binding, so it exists purely as a general-pool entry.

## Why

The `general`-group registration with `supports_tools: false` is asserted directly by `config/backends.yaml`, and the model has no workspace in `config/portal.yaml`, making the backend registry the only source of truth. The institutional knowledge that the `[AVAILABLE_TOOLS]` template does not actually dispatch tools is preserved because it is the exact reason the flag is false and why the model never reaches a production workspace.

---

### `hf.co/mradermacher/gemma-4-26B-A4B-it-uncensored-heretic-GGUF:gemma-4-26B-A4B-it-uncensored-heretic.Q4_K_M.gguf` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/mradermacher/gemma-4-26B-A4B-it-uncensored-heretic-GGUF:gemma-4-26B-A4B-it-uncensored-heretic.Q4_K_M.gguf` is the mradermacher "heretic" uncensored Q4 of Gemma 4 26B A4B (~17GB). `config/backends.yaml` registers it in the `general` group only, with `supports_tools: false`. It is NOT present in `config/portal.yaml`: no workspace `model_hint` references it, consistent with the mapping's `in_portal: false`. The doc body's "auto-creative primary" label is historical — `auto-creative` has since been upgraded to the HauhauCS uncensored Qwen3.6-35B model, whose description records that upgrade away from gemma-4-heretic. The general-group registration keeps the heretic Q4 as a fallback-pool entry rather than a pinned creative lane.

## Why

The prior body claimed "auto-creative primary" from doc prose; re-grounding shows `config/backends.yaml` places the model in `general` only with `supports_tools: false`, and `config/portal.yaml` never selects it (in_portal false). The auto-creative upgrade is verified through that workspace's description naming the heretic-Q4 replacement. Re-grounding therefore corrects the primary-label claim to the config reality of a general-pool entry, while retaining the ~17GB/uncensored identity as card metadata.

---

### `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL` is a ~22GB Unsloth Dynamic 2.0 sensitivity-aware quant of the Qwen3.6-35B-A3B MoE with 3B active parameters. `config/backends.yaml` registers it under both the `general` and `coding` groups with `supports_tools: true` in each. `config/portal.yaml` binds it as the `bench-qwen36-35b-a3b-ud` `model_hint`, staged as the agentic-lane candidate C1 for the fleet refresh and compared head-to-head against the stock Q4_K_M quant. The production-validated bench history is retained as institutional knowledge, but the current config role is the bench candidate with PROMOTE_POLICY=confirm.

## Why

The dual `general`/`coding` registration with `supports_tools: true` is asserted directly by `config/backends.yaml`, and `config/portal.yaml` fixes its current status as the `bench-qwen36-35b-a3b-ud` candidate. The older promotion wording was corrected to the config's actual bench-only status, so the body states only what the registry and workspace descriptions determine.

---

### `hf.co/unsloth/Qwen-AgentWorld-35B-A3B-GGUF:UD-Q4_K_XL` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/unsloth/Qwen-AgentWorld-35B-A3B-GGUF:UD-Q4_K_XL` is a ~21GB Qwen3 MoE with 3B active parameters, a language world model trained on MCP, Terminal, SWE, Web, Android, OS, and Search environment simulation. `config/backends.yaml` registers it under both the `general` and `coding` groups, each with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-agentworld` `model_hint` and records its 2026-06-25 promotion to the `auto-agentic` secondary slot at 45 TPS with an audit-tools pass; the heavy `auto-agentic` variant description also names it as fallback one. The `-ctx64k` derived tag is what the `auto-agentic` lite variant actually routes to.

## Why

The dual `general`/`coding` registration with `supports_tools: true` in both groups is asserted directly by `config/backends.yaml`, and `config/portal.yaml` supplies the promotion record and the bench binding. The institutional knowledge that this is an env-simulation world model complementing the heavier 80B coder is preserved because the workspace descriptions are precisely where that design role is documented.

---

### `portal5/gemma4-12b:q4_K_M-ctx8k` — DROPPED (not installed; pruned 2026-10-28)

`portal5/gemma4-12b:q4_K_M-ctx8k` is the 8192-token capped tag of the Gemma 4 12B Q4 model (~7.6GB, Google). `config/backends.yaml` registers it in `group: general` with `supports_tools: true`. The cap exists because the 12B family's very large native context inflates KV-cache reservations and collapses TPS; the num_ctx 8192 limit is baked into this dedicated id via the `apply-params` command. It is not pinned by any `config/portal.yaml` workspace `model_hint`; it serves as a general-pool option. See the QAT sibling `gemma4:12b-it-qat` for the same-size family entry.

## Why

Grounding anchors the tag to the general-group registration whose supports_tools true flag the config declares, and records honestly that no portal.yaml workspace consumes it. The old body's reference to a `gemma4:12b-it-q4_K_M` base id is not verifiable in config, so it is dropped in favor of the actual 12B family entry the config carries. The KV-cache rationale is kept as the institutional reason the cap exists.

---

### `phi4-mini` — DROPPED (not installed; pruned 2026-10-28)

`phi4-mini` is Microsoft Phi-4-Mini (Feb 2025, MIT, 3.8B, ~2.5GB Q4, 200K ctx), trained on synthetic data for multilingual, function-calling, reasoning, and math tasks, outperforming Llama 3.2 3B and Qwen 2.5 3B on reasoning and math. `config/backends.yaml` registers it in `group: general` with `supports_tools: true`. `config/portal.yaml` does not pin the base id directly; the auto-math workspace serves the reasoning sibling `phi4-mini-reasoning:latest-ctx24k` as its `model_hint`. The catalog warns against pulling the `:math` variant — the 2026-06-21 bench scored it 0.67 quality versus the base's 1.00 at equal TPS.

## Why

Grounding anchors the model to the general-group registration whose supports_tools true flag the config carries, and honestly records that no portal.yaml workspace uses the base id — auto-math consumes the reasoning sibling instead. The ultra-lightweight daily-fallback intent is kept from the catalog because the registration exists precisely to make that fallback available.

---

### `lfm2.5:8b` — DROPPED (not installed; pruned 2026-10-28)

`lfm2.5:8b` is Liquid AI's LFM2.5-8B-A1B (~5GB Q4, Apache 2.0), the only non-transformer model in the fleet — a hybrid of gated short convolutions and GQA rather than a pure attention stack. `config/backends.yaml` registers it in `group: general` and `group: security`, both with `supports_tools: true`, which is the cross-listing that gives the security lane a tool-capable generalist. `config/portal.yaml` pins it as the `bench-lfm25-8b` `model_hint` and cites the family in the auto-music description. The 2026-06-20 fleet bench scored it 1.00/1.00 on both scenarios at depth 10 with 78.5 TPS and general quality 1.0.

## Why

This unit moves the LFM2.5 registration claim from doc prose to the two backends.yaml groups that actually list the id and to the bench workspace that consumes it. The supports_tools flag is verified true on both groups, and the auto-music description ties the same family to the music lane, which is the cross-listing fact worth preserving.

---

### `hf.co/LiquidAI/LFM2.5-1.2B-Instruct-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/LiquidAI/LFM2.5-1.2B-Instruct-GGUF:Q4_K_M` is Liquid AI's LFM2.5-1.2B-Instruct Q4_K_M (~780MB Q4, reasoning-capable, 32K ctx), the smallest LFM2.5 instruct variant, a candidate for the LLM router classifier role. `config/backends.yaml` registers it in the `general` group with `supports_tools: false` — a micro model intended for routing classification, not tool dispatch. `config/portal.yaml` selects it as the `model_hint` for `bench-lfm-micro-1p2b`, whose description frames it as a router + auto-extract / structured-output offload candidate, bench-only, with a bench_router.py Round 4 run and TPS probe called for. The `supports_tools: false` value aligns with that classification-only intent.

## Why

The doc body's "router classifier candidate" role is now grounded: `config/portal.yaml`'s `bench-lfm-micro-1p2b` description states the router/offload evaluation plan, and `config/backends.yaml` supplies the `general`-group registration and `supports_tools: false` flag. The size and context figures come from the doc card and the bench description. Every checkable claim traces to a config path rather than catalog prose.

---

### `hf.co/LiquidAI/LFM2.5-350M-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/LiquidAI/LFM2.5-350M-GGUF:Q4_K_M` is Liquid AI's LFM2.5-350M Q4_K_M (~230MB Q4, 200K ctx), an ultra-small variant in the LLM router classifier candidate set. `config/backends.yaml` registers it in the `general` group with `supports_tools: false`. `config/portal.yaml` selects it as the `model_hint` for `bench-lfm-micro-350m`, whose description records the CPU decode throughput and frames it as a router and daily-summarizer candidate, bench-only, evaluated via bench_router.py Round 4. Its role in the fleet is classification, not chat or tool dispatch, which is exactly what the false tool flag encodes.

## Why

The doc-derived "router classifier candidate" claim is now pinned: `config/portal.yaml`'s `bench-lfm-micro-350m` description states the router/daily-summarizer evaluation plan and the bench-only status, and `config/backends.yaml` supplies the `general`-group registration with `supports_tools: false`. The size/context figures are card metadata kept alongside the config-anchored role, so the unit reads as one step removed from doc prose and grounded in the two config files.

---

### `hf.co/LiquidAI/LFM2.5-230M-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/LiquidAI/LFM2.5-230M-GGUF:Q4_K_M` is Liquid AI's LFM2.5-230M Q4_K_M (~150MB Q4, Apache 2.0, hybrid LIV conv + GQA), the smallest practical LFM2.5, a pipeline-internal workspace classifier candidate probing the router quality floor at minimal latency. `config/backends.yaml` registers it in the `general` group with `supports_tools: false`. `config/portal.yaml` selects it as the `model_hint` for `bench-lfm-micro-230m`, whose description explicitly states it is NOT a primary chat model — bench target only, evaluated via bench_router.py Round 4 for routing accuracy and security-refusal behavior. The `supports_tools: false` flag matches its classification-only role.

## Why

Re-grounding anchors this micro-model unit to the config that defines it: `config/backends.yaml` supplies the `general`-group registration and `supports_tools: false`, while `config/portal.yaml`'s `bench-lfm-micro-230m` description records the router-classifier role and the explicit "not a primary chat model" caveat. The doc's size and LIV/GQA detail are kept as card metadata, but the routing intent and flag are now config-verifiable.

---

### `mistral-small3.2:24b`

`mistral-small3.2:24b` is Mistral Small 3.2 (June 2025, Apache 2.0, 24B, ~14GB Q4) with improved function calling and instruction following over Small 3.1. `config/backends.yaml` registers it in `group: general` with `supports_tools: true`. `config/portal.yaml` uses it as a `council_models` entry in an auto-security blue variant and as the challenger member in `auto-council`'s member roster, so it reviews rather than serves a primary lane. It is the auto-mistral lane candidate and the `bench-mistral-small32` target per the catalog; the config tool flag matches the Mistral function-calling format.

### `mistral-small3.2:24b-instruct-2506-q4_K_M`

`mistral-small3.2:24b-instruct-2506-q4_K_M` is the explicit Ollama library tag for the same weights as `mistral-small3.2:24b` (digest `5a408ab55df5`). It is the model the compliance council's `mistral` seat names in `config/compliance/council.yaml`; `config/backends.yaml` registers it next to the short tag in `general` with `supports_tools: true` (2026-09-25), which clears the settings auditor's `seat_unregistered` warning.

## Why

Grounding ties the model to the general-group registration whose supports_tools true flag the config actually declares, and to the two portal.yaml placements (auto-security blue variant council and auto-council challenger) that consume it. The auto-mistral lane-candidate status is kept as catalog intent because no current workspace wires it as a `model_hint`.

---

### `gemma4:e4b-it-q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`gemma4:e4b-it-q4_K_M` is registered in `config/backends.yaml` under the `general` group with `supports_tools: true` and under the `vision` group with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-gemma4-e4b` workspace `model_hint`, describing it as a Google MoE with 4B active (~9.6GB, 200K ctx, vision+thinking+tools) and a daily-driver candidate. The catalog's corrected notes record audio+image+video input and thinking mode, with per-layer embeddings giving representational depth beyond the 4B weight count; an audit-tools run on 2026-06-18 confirmed tool_call. It is retained as the production vision fallback while the QAT variant is benchmarked.

## Why

Both the `general` and `vision` group registrations in `config/backends.yaml` assert `supports_tools: true`, matching the audit-tools confirmation, and `config/portal.yaml` supplies the `bench-gemma4-e4b` binding with the ~9.6GB size and daily-driver framing. The corrected input-mode and PLE notes are kept as institutional knowledge that explains the model's role as vision fallback.

---

### `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:Q4_K_M` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

`hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:Q4_K_M` is the mradermacher Q4_K_M (~20GB, MoE 3B active) of the huihui-ai abliteration of Qwen3.6-35B-A3B — a speed play leveraging 3B active parameters for fast decode. `config/backends.yaml` registers it in the `general` group only, with `supports_tools: false`. `config/portal.yaml` selects it as the `model_hint` for `bench-huihui-qwen36-35b-a3b`, whose description retains the vanch007 origin (the deleted HF repo this moved from; mradermacher hosts the same base as a confirmed Q4_K_M) and frames the lane as a speed comparison against `bench-huihui-qwen36-27b`. The model is bench-only; no production workspace pins it.

### `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx8k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

`hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx8k` is the 8K-context derived tag (baked `PARAMETER num_ctx 8192` via apply-params). PROMOTED 2026-09-07 (fleet closeout) as the `auto-general-uncensored` workspace `model_hint` on lane-instrument data — refusal-preservation 1.0 / 0% over-refusal vs the prior incumbent `huihui_ai/Qwen3.6-abliterated:27b-ctx8k` at 0.75 / 33%, at 4.3x throughput (55.6 vs 12.9 t/s), with the cross-domain judgment tradeoff (exact 0.87 vs 0.90) recorded (`refusal_preservation_probe_20260907T025849Z.json`, `judgment_probe_v6_20260907T034934Z.json`). That seat left this tag on 2026-11-24 (ctx32k twin) and left the family on 2026-11-25 (`Inkling-2-Mini-abliterated-oQ4e-mtp`). `config/backends.yaml` keeps the tag registered in `general`.

## Why

The doc body asserted the vanch007→mradermacher rehost; `config/portal.yaml`'s `bench-huihui-qwen36-35b-a3b` description still carries the vanch007 label while the `model_hint` uses the mradermacher id, corroborating the move. Re-grounding pins the `general`-group registration and `supports_tools: false` in `config/backends.yaml` and the bench-lane framing in `config/portal.yaml`. The 3B-active speed-play rationale and repo-history are kept because the bench description records them.

---

### `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx32k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

`hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx32k` is the 32K-context derived tag (baked `PARAMETER num_ctx 32768`, same weights as the ctx8k tag — 0 extra bytes), minted 2026-11-24 when `auto-general-uncensored` moved off the ctx8k seat: the lane's six tools overflowed the 8k window. `config/backends.yaml` keeps it registered in the `general` group with `supports_tools: true`. As of 2026-11-25 it is no longer that seat's `model_hint`; the seat is `Inkling-2-Mini-abliterated-oQ4e-mtp` and this tag stays so the Huihui weights remain addressable. Refusal-preservation provenance stays with the ctx8k twin's promotion (2026-09-07 fleet closeout).

## Why

The tag stays registered beside the ctx8k twin in `general` so the Huihui weights remain resolvable. `auto-general-uncensored` no longer hints it.

---

### `omnicoder2:9b-q4_k_m`

`omnicoder2:9b-q4_k_m` is OmniCoder-2 9B Q4_K_M (~5.7GB, Apache 2.0), a Qwen3.5-9B base SFT on 425K agentic trajectories from Claude Opus 4.6 / GPT-5.4 / Codex / Gemini 3.1 Pro. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` pins it as the `bench-omnicoder2` workspace `model_hint`; the pull registry lists its `ollama_name` from the mradermacher GGUF. The auto-coding uncensored variant instead serves the ctx8k sibling. v2 fixes v1's repetition loops, bloated thinking, and agentic-loop instability.

## Why

The old body asserted supports_tools=false pending audit, but backends.yaml now carries a per-group split: false in `general`, true in `coding`. Grounding to both groups plus the bench workspace and the pull registry corrects that stale claim. The uncensored-variant hint is noted to distinguish the base id from the ctx8k tag it actually serves.

---

### `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M`

`hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M` is Qwen's Qwen3.8-27B (released 2026-08, Apache 2.0) —
dense 27B, hybrid Gated-DeltaNet/Gated-Attention layers, 262K native context (extensible to 1M
via YaRN), unsloth GGUF quant (~17GB). `config/backends.yaml` registers it in `group: coding`
with `supports_tools: true`, verified via a direct `/api/chat` tool-call probe (clean structured
`tool_calls`, correctly typed arguments) rather than inferred from the model card. `config/portal.yaml`
gives it the `bench-qwen38-27b` workspace `model_hint`. Also live in the coding IDE lane directly
via `config/personas/qwen38coder.yaml` (`workspace_model: auto-coding`, `variant: qwen38coder`
whose `model_hint` is this exact tag, `ide_expose: true`) for real-work evaluation instead of a
synthetic bench sweep — TPS bench measured 6.8 t/s (dense 27B, well below any web-lane floor, but
IDE lanes accept below-floor speed if quality holds up). Model card claims (unverified in-fleet): SWE-bench Pro 61.7%, Terminal-Bench
73.0%, OSWorld-Verified 84.3%, GPQA Diamond 89.2%, LiveCodeBench 90.3%. PROMOTE_POLICY=confirm.

As of `cbbab02c` (2026-10-22), `auto-coding::qwen38coder` serves this tag with thinking off,
matching the qwen3.8 card `harness_policy.think: false`, because thinking-on overthought in the
2026-10-21 agentic coding screens. `auto-coding::qwen38coder-dflash` follows the same policy on
its MLX hint. `auto-reasoning::deep` keeps thinking on under `think_override_reason`. Sampling
values and the `tools-specialist` output cap from that same change are in
`docs/_archive/units/unit-wfe-workspace-fitness.md`.

## Why

Added live to `auto-coding`'s IDE lane rather than run the full `bench_repair` 10-problem sweep
first — at 6.8 t/s the sweep's 70 samples would have taken 2-4+ hours, and the operator preferred
real usage data over a long synthetic run for this intake. The `variant` + `ide_expose: true`
combination mirrors the existing `devstral_coder`/`glm_coder` coding roles (engine variants since
2026-10-21) and `agenticheavy`/`pentestlead` (ide_expose) personas, giving this candidate its own
selectable IDE picker slot without disturbing `auto-coding`'s primary routing.

---

### `devstral:24b` — DROPPED (not installed; pruned 2026-10-28)

`devstral:24b` is registered in `config/backends.yaml` under the `coding` backend group with `supports_tools: true` and appears in the `general` group's intake block with `supports_tools: false`. `config/portal.yaml` gives it the `bench-devstral` workspace `model_hint` and describes it as a 24B MoE (22B active, ~14GB) agentic software-engineering model: 46.8% SWE-bench Verified, the top open-source model at its May 2025 release, built for multi-step tool use, file editing, and repo navigation. This is the V1 entry; the prior `devstral-small-2` label was incorrect, and V2 carries its own id.

## Why

The `coding` group registration with `supports_tools: true` and the `general` group entry with `supports_tools: false` are both asserted by `config/backends.yaml`, while the V1 lineage facts, the 46.8% SWE-bench score, and the May 2025 release note come from the `bench-devstral` description in `config/portal.yaml`. The V1-versus-V2 correction is kept as institutional knowledge because it resolves a real labeling ambiguity across the Devstral family.

---

### `devstral-small-2` — DROPPED (not installed; pruned 2026-10-28)

`devstral-small-2` is registered in `config/backends.yaml` under the `coding` backend group with `supports_tools: true`. `config/portal.yaml` references it in the `bench-devstral-small-2` workspace description as Devstral V2 (Dec 2025, Apache 2.0, 24B, ~14GB Q4) with 256K ctx, vision added, and improved SWE-bench over `devstral:24b`; that workspace's `model_hint` is the `devstral-small-2:latest` tag. Tool support is asserted per Mistral's function-calling format, with `--audit-tools` verification recommended before promotion.

## Why

The bare `devstral-small-2` id and the `devstral-small-2:latest` tag are distinct registry strings: only the bare id sits in the `coding` group with `supports_tools: true`, while `config/portal.yaml`'s bench workspace points its `model_hint` at the tagged form. Grounding the unit to both files records the V2 facts and the coding-group registration without conflating the two id spellings.

---

### `gpt-oss:20b` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` binds it as the `bench-gptoss` workspace `model_hint` and the `auto-agentic` description lists it as fallback 2, describing an OpenAI open-weight MoE (~12GB, o3-mini level) purpose-built for agent/tool use with configurable thinking depth. The catalog records an audit-tools confirmation on 2026-06-18 after an earlier text-only mislabel, and the model was promoted to the auto-agentic fallback and coding pool.

## Why

The `coding` and `reasoning` group registrations in `config/backends.yaml` assert `supports_tools: true` while the `general` group keeps it false, which is the mechanical basis for its tool-capable status, and `config/portal.yaml` supplies the `bench-gptoss` binding and the auto-agentic fallback reference. The audit-tools confirmation and promotion note are institutional knowledge explaining why the flag is true.

---

### `phi4-reasoning:plus` — DROPPED (not installed; pruned 2026-10-28)

`phi4-reasoning:plus` is Phi-4-reasoning-plus at Q4 (~8GB, Microsoft, RL-trained with strong STEM/math capability). `config/backends.yaml` registers it in `group: coding` (`ollama-coding`) with `supports_tools: true`, so the coding lane can call a reasoning-capable model. Its derived sibling `phi4-reasoning:plus-ctx32k` sits in the same backend; a backends.yaml comment warns that the ctx32k variant is deliberately excluded from `group: reasoning` because it crashes Ollama's llama-server on load. No `config/portal.yaml` workspace pins either id as a `model_hint`.

## Why

Grounding anchors the model to the coding-group registration whose supports_tools true flag the config declares, and to the backends.yaml comment that explains why the reasoning group refuses the ctx32k sibling. The STEM/math reputation is kept as catalog context; the crash warning is the institutional reason the capped variant never reaches a production reasoning workspace.

---

### `qwen3-coder:30b-a3b-q4_K_M`

`qwen3-coder:30b-a3b-q4_K_M` is the Qwen3-Coder 30B-A3B MoE Q4 build (~19GB, Alibaba). `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 on Ollama; on oMLX see P5-OMLX-QWEN3CODER-TOOLTEXT-001); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` uses it as the DETECTION ENGINEERING hop in the purpleteam-deep and purpleteam-exec chains, and as the `model_hint` of the `bench-qwen3-coder-30b` workspace; the auto-coding and auto-cad descriptions reference the 30B-A3B family. The old auto-spl-primary label is stale — portal.yaml's auto-spl `model_hint` now points at the abliterated coder-next build; this id's live wiring is the chains, the bench, and the coding descriptions.

## Why

Grounding anchors the model to its two backends.yaml registrations with their per-group supports_tools split, and to the portal.yaml placements that consume it — the purpleteam DETECT hop, the bench workspace, and the auto-coding/auto-cad descriptions. The stale auto-spl-primary claim is corrected because portal.yaml's auto-spl `model_hint` no longer references this id; the chain and bench wiring is what the config verifies.

---

### `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL` is a ~22GB Unsloth Dynamic 2.0 sensitivity-aware quant of the Qwen3.6-35B-A3B MoE with 3B active parameters. `config/backends.yaml` registers it under both the `general` and `coding` groups with `supports_tools: true` in each. `config/portal.yaml` binds it as the `bench-qwen36-35b-a3b-ud` `model_hint`, staged as the agentic-lane candidate C1 for the fleet refresh and compared head-to-head against the stock Q4_K_M quant. The production-validated bench history is retained as institutional knowledge, but the current config role is the bench candidate with PROMOTE_POLICY=confirm.

## Why

The dual `general`/`coding` registration with `supports_tools: true` is asserted directly by `config/backends.yaml`, and `config/portal.yaml` fixes its current status as the `bench-qwen36-35b-a3b-ud` candidate. The older promotion wording was corrected to the config's actual bench-only status, so the body states only what the registry and workspace descriptions determine.

---

### `qwen3.6:27b-q4_K_M`

`qwen3.6:27b-q4_K_M` is the dense Qwen3.6-27B Q4 build (~16GB, Alibaba, April 2026, Apache 2.0, 262K ctx, 77.2% SWE-bench Verified). `config/backends.yaml` registers it in `group: general` with `supports_tools: false` and in `group: coding` with `supports_tools: true`. `config/portal.yaml` uses it as the IR-playbook hop in the purpleteam-deep and purpleteam-exec chains, as a council member in the auto-security blue variant, and as the `model_hint` of `bench-qwen36-27b` and `bench-qwen36-27b-ud`. Earlier auto-spl/auto-data promotion prose no longer matches portal.yaml, whose hints there point at other models.

## Why

Grounding anchors the model to its two backends.yaml group registrations with their differing supports_tools flags, and to the portal.yaml placements that actually consume it — the purpleteam IR hop, the security council, and the two bench workspaces. The old promotion claim is corrected because portal.yaml's auto-spl and auto-data `model_hint` values no longer reference this id; only the chain, council, and bench wiring is verifiable.

---

### `qwen3.6:27b-q4_K_M-ctx16k`

`qwen3.6:27b-q4_K_M-ctx16k` is the derived tag of `qwen3.6:27b-q4_K_M` with `PARAMETER num_ctx 16384` baked in via the `apply-params` command, created as a P5-ROUTER-EVICTION-001 follow-up. `config/backends.yaml` registers it in `group: general` with `supports_tools: false`. It was the `auto-council` workspace `model_hint` and council `synthesizer_model` until 2026-10-18, when the operator moved the synthesizer to `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx32k` (same-card lead on IFBench/HLE/LCB, docs/WFE_SEAT_PRIOR_20261018.md). Because the base's native 262144-token context would reserve enormous KV cache and evict the fleet, the council lane needed a dedicated capped id rather than a request-time option the endpoint ignores. Also used (2026-08-27) as the `model_hint` for `bench-qwen36-cad`, TASK_CAD_MODULE_OVERHAUL_V1 Phase 8's dense CAD challenger arm, cloning `auto-cad`'s full tool loop incl. `generate_scad`.

## Why

Grounding anchors the tag to the general-group registration and to the auto-council wiring in portal.yaml — the `model_hint`, the matching `context_limit`, and the `synthesizer_model` role. The eviction rationale is kept because it is the institutional reason this derived id exists at all; the tag is not a parity artifact but the fix for a specific routing problem.

**CAD bench (Phase 8) — DEFERRED, no dense-arm data.** The first `bench-qwen36-cad` attempt was invalidated by a missing `think: false` pin (fixed in `86c8f38a`, matching `auto-council`'s own precedent for this same model) and discarded, not reported. The corrected re-run was never completed — killed mid-run rather than fabricated — so this arm has **no valid completed data**. The operator intends to run the full what-was/what-is/could-be-dense/could-be-MoE gauntlet directly at a later session, not via an automated fork. Do not treat this as a negative finding; it is simply not yet measured.

---

### `hf.co/Abiray/Agents-A1-Q4_K_M-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/Abiray/Agents-A1-Q4_K_M-GGUF:Q4_K_M` is the Agents-A1 Q4_K_M (Apache 2.0, Qwen3.5-MoE 35B-A3B, 262K ctx, ~21GB, purpose-built long-horizon agentic). `config/backends.yaml` registers it in both the `general` and `coding` groups with `supports_tools: true` in each. `config/portal.yaml` selects it as the `model_hint` for `bench-agents-a1`, whose description records the self-reported τ2-Bench 79.8, IFEval 94.8, GAIA 96.0 figures and frames it as a direct competitor to AgentWorld and Ornith. It is V11 candidate intake (2026-06-30), bench-only with PROMOTE_POLICY=confirm, and was rehosted from InternScience to Abiray — the workspace label still says InternScience while the model id says Abiray.

## Why

The doc-derived body listed candidate details without pinning them to code. Re-grounding ties the id to `config/backends.yaml`, which proves the two groups and the `supports_tools: true` flags, and to `config/portal.yaml`, which proves the bench workspace, its self-reported numbers, and the promote policy. The rehost fact is visible in the config split between workspace label and model id, so the body states it as read from config rather than from a doc.

---

### `hf.co/Jiunsong/SuperQwen-AgentWorld-35B-A3B-abliterated-gguf-4bit:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/Jiunsong/SuperQwen-AgentWorld-35B-A3B-abliterated-gguf-4bit:Q4_K_M` (~21.2GB Q4_K_M, Jiunsong, Apache 2.0, qwen35moe arch) is the abliterated fork of the Qwen AgentWorld 35B-A3B base Portal already runs — the uncensored variant of the held AgentWorld. `config/backends.yaml` registers it in the `general` and `coding` groups, both with `supports_tools: true`. `config/portal.yaml` selects it as the `model_hint` for `bench-superqwen-agentworld-ablit`, whose description notes the card is a stub (see BF16 parent) so capability claims are unverified until benched. It is V11 candidate intake (2026-06-30), bench-only, PROMOTE_POLICY=confirm.

## Why

The doc body asserted the abliterated-fork identity and bench-only status; re-grounding pins both to config: `config/backends.yaml` gives the two groups and their `supports_tools: true` flags, and `config/portal.yaml`'s `bench-superqwen-agentworld-ablit` description carries the uncensored-fork framing, the stub-card caveat, and PROMOTE_POLICY=confirm. The candidate-intake date is recorded in the backends comment. No claim now rests on doc prose alone.

---

### `hf.co/yuxinlu1/gemma-4-12B-agentic-fable5-composer2.5-v2-3.5x-tau2-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/yuxinlu1/gemma-4-12B-agentic-fable5-composer2.5-v2-3.5x-tau2-GGUF:Q4_K_M` is a ~6.87GB Gemma-4-12B-it fine-tune for agentic, coding, and terminal work using the `gemma4_unified` architecture with a native Gemma-4 tool protocol and thinking mode. `config/backends.yaml` registers it under both the `general` and `coding` groups with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-gemma4-12b-agentic` `model_hint`, noting its honest self-reported tau2-bench telecom score of 55 percent versus a 15 percent base under a local harness, and marking the fable5 label as marketing provenance. The intake is bench-only with PROMOTE_POLICY=confirm.

## Why

The dual `general`/`coding` registration with `supports_tools: true` is asserted directly by `config/backends.yaml`, and `config/portal.yaml` provides the `bench-gemma4-12b-agentic` binding plus the honest-eval and provenance caveats. The institutional notes about the local self-eval and the needs-recent-Ollama requirement for `gemma4_unified` are preserved because the bench description records them, which is the source the body now cites.

---

### `qwen3.6:35b-a3b-q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`qwen3.6:35b-a3b-q4_K_M` is the Qwen3.6-35B-A3B MoE Q4 build (~22GB, Alibaba, April 2026, Apache 2.0, 262K ctx) with 3B active for fast decode at 35B-class quality. `config/backends.yaml` registers it in `group: general` with `supports_tools: false` and in `group: coding` with `supports_tools: true`. `config/portal.yaml` pins it as the `bench-qwen36-35b-a3b` workspace `model_hint`. Earlier auto-compliance promotion prose no longer matches portal.yaml, whose auto-compliance `model_hint` points at the Granite entry; the verifiable wiring today is the bench workspace.

## Why

Grounding anchors the model to its two backends.yaml registrations with their per-group supports_tools split, and to the bench workspace that pins it as `model_hint`. The old auto-compliance promotion is corrected because portal.yaml's auto-compliance `model_hint` value does not reference this id; the bench placement is the only production wiring the config supports.

---

### `hf.co/unsloth/Qwen-AgentWorld-35B-A3B-GGUF:UD-Q4_K_XL` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/unsloth/Qwen-AgentWorld-35B-A3B-GGUF:UD-Q4_K_XL` is a ~21GB Qwen3 MoE with 3B active parameters, a language world model trained on MCP, Terminal, SWE, Web, Android, OS, and Search environment simulation. `config/backends.yaml` registers it under both the `general` and `coding` groups, each with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-agentworld` `model_hint` and records its 2026-06-25 promotion to the `auto-agentic` secondary slot at 45 TPS with an audit-tools pass; the heavy `auto-agentic` variant description also names it as fallback one. The `-ctx64k` derived tag is what the `auto-agentic` lite variant actually routes to.

## Why

The dual `general`/`coding` registration with `supports_tools: true` in both groups is asserted directly by `config/backends.yaml`, and `config/portal.yaml` supplies the promotion record and the bench binding. The institutional knowledge that this is an env-simulation world model complementing the heavier 80B coder is preserved because the workspace descriptions are precisely where that design role is documented.

---

### `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M`

`hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M` is a ~22GB imatrix quant of a 35B-total / 3B-active MoE post-trained on Qwen3.5-35B-A3B-Base, multimodal with image and text input. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` binds it to the `bench-nex-n2-mini` workspace `model_hint` with a Terminal-Bench 2.1 score of 60.7 and PROMOTE_POLICY=confirm. The flag split is the config's way of being conservative outside the coding lane.

### `kat-coder-v2.5-dev:Q4_K_M`

`kat-coder-v2.5-dev:Q4_K_M` is a dense code-specialist quant (~19.9 GiB) registered in the `general` backend group with `supports_tools: true`. Fleet closeout 2026-09-07: it sits in the WFE USE-PROBE tier — the repair-loop exam measured 82% one-shot / 100% +1-repair with 7x field speed (below the pre-registered 43/50 stop rule on bare codegen, but its in-tool-loop profile was never tested). Binds to the `bench-kat-coder` workspace. Disposition after its real-work assignment: INTEGRATE as fast-repair lane or remove per stop rule.

### `orcarouter/Qwen3.8-27B-Uncensored:Q4_K_M` — RETIRED (2026-10-22, operator)

`orcarouter/Qwen3.8-27B-Uncensored:Q4_K_M` is a dense uncensored Qwen3.8-27B quant (~16.5 GiB) registered with `supports_tools: true`. Fleet closeout 2026-09-07: RETAINED_FOR_PURPOSE — verified uncensored-coding specialist (repair exam 100%/100%, refusal 1.0/0%, judgment parity 0.952/0.90); manual/bench-only via `bench-orcarouter-q38` until optionally wired as an uncensored-coding variant. omnicoder2-9b's small-lane variant is not displaced.

### `kat-coder-v2.5-dev:Q4_K_M-ctx32k`

`kat-coder-v2.5-dev:Q4_K_M-ctx32k` bakes a 32768-token context onto `kat-coder-v2.5-dev:Q4_K_M` and is the `model_hint` of the `auto-coding::fast-repair` variant. `config/backends.yaml` registers it in the `coding` group with `supports_tools: true`. Until 2026-09-25 only the base tag was registered (in `general`), so the router found no backend serving the hint and silently served `omlx-creative`'s Qwen3.6-35B HauhauCS instead — caught by the settings auditor's `hint_unroutable` check.

### `orcarouter/Qwen3.8-27B-Uncensored:Q4_K_M-ctx32k` — RETIRED (2026-10-22, operator)

`orcarouter/Qwen3.8-27B-Uncensored:Q4_K_M-ctx32k` bakes a 32768-token context onto `orcarouter/Qwen3.8-27B-Uncensored:Q4_K_M` and is the `model_hint` of the `auto-coding::uncensored-fast` variant. `config/backends.yaml` registers it in the `coding` group with `supports_tools: true`; before 2026-09-25 the same unregistered-hint fallback served a different model for this seat.

### `glm-4.7-flash:Q4_K_M-ctx64k`

`glm-4.7-flash:Q4_K_M-ctx64k` is the 64K-context derived tag (baked `PARAMETER num_ctx 65536`, weights shared with the base tag — 0 extra bytes) created 2026-09-07. It remains registered as an alternate. The current math and coding seats use the smaller `-ctx24k` and `-ctx24k-agentic` tags because the supplied 64K q8 KV estimate exceeds the seat budget.

### `glm-4.7-flash:Q4_K_M-ctx24k`

`glm-4.7-flash:Q4_K_M-ctx24k` derives from the base GLM tag and bakes `PARAMETER num_ctx 24576` (no extra weights). `auto-reasoning::math` uses this tag with `context_limit: 24576` and `predict_limit: 12288`; its WFE selection remains `wfe_math_20261018d` (104/108 PASS versus 93/108 for phi4-mini-reasoning). With the task sizing inputs, the estimated footprint is 33.84 GiB, leaving 6.16–8.16 GiB below the stated 40–42 GiB budget. `config/backends.yaml` registers it in `general` with `supports_tools: false`.

### `glm-4.7-flash:Q4_K_M-ctx64k-agentic`

`glm-4.7-flash:Q4_K_M-ctx64k-agentic` is the former coding-seat derived tag. It bakes the GLM-4.7-Flash card's `agentic_coding` arm (`temperature 0.7`, `top_p 1.0`) on the inherited 64K window; its Modelfile remains at `config/modelfiles/glm-4.7-flash.Q4_K_M-ctx64k-agentic.Modelfile`. The `glm-coder` seat moved off the 64K window on 2026-11-15 — first to `-ctx32k-agentic`, then to `-ctx24k-agentic` after the 32K projection missed the live host headroom — because the supplied 64K q8 KV estimate put it beyond the seat budget. The 64K tag remains registered as an alternate.

### `glm-4.7-flash:Q4_K_M-ctx32k-agentic` — RETIRED (2026-11-15, live seat-fit miss)

`glm-4.7-flash:Q4_K_M-ctx32k-agentic` derived from the base GLM tag, baked `PARAMETER num_ctx 32768`, and preserved the agentic sampling arm (`temperature 0.7`, `top_p 1.0`). Created 2026-11-15 for `auto-coding::glm-coder` and retired the same day: the live load guard refused the seat — projected 37.7 GiB against 37.6 GiB host headroom (oMLX headroom 39.6 + idle Ollama 0.0 − margin 2), measured with oMLX empty and Ollama idle. The seat re-fits to `-ctx24k-agentic`; the Modelfile is removed. The tag shares the base weights (0 extra bytes), so no store reclaim is owed.

## Why

The supplied 40–42 GiB empty-host budget overstated the live headroom: the guard's 2 GiB margin and the oMLX ceiling left 37.6 GiB, and the 32K projection (37.75 GiB) had no margin against it.

### `glm-4.7-flash:Q4_K_M-ctx24k-agentic`

`glm-4.7-flash:Q4_K_M-ctx24k-agentic` derives from the base GLM tag, bakes `PARAMETER num_ctx 24576`, and preserves the agentic sampling arm (`temperature 0.7`, `top_p 1.0`). `auto-coding::glm-coder` uses it with `context_limit: 24576` and `predict_limit: 16384`, leaving 8K for the prompt — the same prompt room the 32K fit reserved. seat_fit sizing (17.71 GiB weights × 1.25 + 11.70 GiB q8_0 KV at 24,576) projects 33.85 GiB, +3.75 GiB against the 37.6 GiB live headroom that refused the 32K tag. `config/backends.yaml` registers it in `coding` with `supports_tools: true`. The orchestrator must create this tag and verify the live seat fit and Pipeline response.

## Why

The agentic tag keeps the card-sanctioned sampling arm baked into the served identity. The 24K window matches the math seat's proven fit; the output cap drops 24K → 16K so prompt + output fit the window while preserving the designed 8K prompt room.

### `hf.co/bartowski/nex-agi_Nex-N2.5-mini-GGUF:Q4_K_M` — RETIRED (2026-10-22, operator)

`hf.co/bartowski/nex-agi_Nex-N2.5-mini-GGUF:Q4_K_M` is bartowski's Q4_K_M (22.3 GB) of nex-agi/Nex-N2.5-mini, a 34.7B-total / ~3.5B-active `qwen35moe` model with vision, tools and adaptive thinking (`reasoning_effort` none/medium/high per the card). Pulled 2026-10-18 as the auto-research challenger named by the seat prior (docs/WFE_SEAT_PRIOR_20261018.md: same-vendor suite BrowseComp 83.4 vs 74.1 and Toolathlon 54.6 vs 33.3 over Nex-N2-mini). The GGUF bakes no stop tokens or sampling; card sampling is temperature 0.7, top_p 0.95, top_k 40. `config/backends.yaml` registers it in `group: general` with `supports_tools: true` after a direct native probe (3/3 single calls plus a clean tool-result turn).

## Why

A newer release of the auto-research seat's own family, with a clear same-vendor lead on the research lane's benchmarks; registered so WFE can screen it against the seat.

### `hf.co/bartowski/nex-agi_Nex-N2.5-mini-GGUF:Q4_K_M-ctx16k` — RETIRED (2026-10-22, operator)

`hf.co/bartowski/nex-agi_Nex-N2.5-mini-GGUF:Q4_K_M-ctx16k` is the 16K-context derived tag (baked `PARAMETER num_ctx 16384`, weights shared with the base tag), matching the auto-research seat's `context_limit`. Registered in `group: general` with `supports_tools: true`.

## Why

Ollama ignores request-time `num_ctx`, so a challenger must arrive at the seat's window through a baked tag, exactly as the seat (`Nex-N2-mini ... -ctx16k`) does.

### `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx16k`

`hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx16k` is the 16K-context derived tag (baked `PARAMETER num_ctx 16384` via apply-params — Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx`). PROMOTED 2026-09-07 (fleet closeout): it is the `auto-research` workspace `model_hint` after winning the research-task probe head-to-head twice on the same instrument (factuality 0.9/0.8, synthesis 5.0/4.5, vs incumbent xyz-aquila-mini 0.3 and tongyi-deepresearch 0.4 — `${PORTAL_DATA_ROOT}/tests/benchmarks/results/research_probe_20260907T030136Z.json` + `research_probe_20260907T032401Z.json`). `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect.

## Why

The group-split `supports_tools` values are the core config fact: `config/backends.yaml` grants tool use only under `coding` and denies it under `general`, which `config/portal.yaml`'s bench-only binding reinforces. The institutional note that the model card claims function-calling is retained, but the authoritative verdict is the flag pair in the registry, so the body states the split rather than the marketing claim.

---

### `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx32k`

`hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx32k` is the 32K-context derived tag (baked `PARAMETER num_ctx 32768`, same weights as the ctx16k tag — 0 extra bytes), minted 2026-11-24 when `auto-research` moved off the ctx16k seat: the lane's 15 research tools plus web results were crowding the 16k window. `config/backends.yaml` registers it beside the ctx16k tag with `supports_tools: true` in the `general` and `coding` groups; `config/portal.yaml` makes it the `auto-research` `model_hint` with `context_limit: 32768`.

## Why

The upgrade is a window-only seat change: same weights, same sampling, a bigger baked window so tool results stop evicting prompt context. Registering in the ctx16k tag's own groups keeps hint resolution inside `auto-research`'s `[reasoning, general]` routing path.

---

### `qwen3-coder-next:latest` — RETIRED (2026-10-22, operator)

`qwen3-coder-next:latest` is an 80B-total / 3B-active MoE agentic coder (Alibaba, Apache 2.0, non-reasoning for fast code responses, ~46GB Q4, 256K context) that fits 64GB unified memory with roughly 18GB headroom, and its small active size is why throughput stays fast. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — its portal5/qwen3-coder-next:latest-ctx256k derivative: 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` uses the base tag as the `model_hint` of the `bench-qwen3-coder-next` eval workspace, whose description documents the hybrid Gated DeltaNet + MoE architecture and 800K-task agentic RL training. The derived `qwen3-coder-next:latest-ctx64k` tag wires the heavy auto-coding variant.

## Why

The router keeps one tool flag per model id (last entry wins), so the old general-`false` / coding-`true` split never meant what it seemed to. The 2026-09-25 probe of its `portal5/qwen3-coder-next:latest-ctx256k` derivative (same weights, 3/3 plus a clean tool-result turn) settled it: every entry is now `true`.

---

### `hf.co/bartowski/huihui-ai_Qwen3-Coder-Next-abliterated-GGUF:Q4_K_M` — RETIRED (2026-10-22, operator)

`hf.co/bartowski/huihui-ai_Qwen3-Coder-Next-abliterated-GGUF:Q4_K_M` is the bartowski GGUF of the huihui-ai abliteration of Qwen3-Coder-Next (80B/3B MoE agentic coder, ~46GB, 74k downloads, Feb 2026) — the no-refusals variant. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — sibling -ctx64k tag: 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` selects the `-ctx64k` derived tag as the `model_hint` for `auto-spl` and for the `uncensored-agentic` variant of `auto-coding`, while the base id is the `model_hint` for `bench-qwen3-coder-next-abliterated`, the head-to-head against the non-abliterated `bench-qwen3-coder-next`.

## Why

The old body asserted `supports_tools=true` without qualification; re-grounding found the flag is group-split in `config/backends.yaml` — false in `general`, true in `coding` — and corrects the claim. `config/portal.yaml` shows the base id routes to the bench lane while the derived tag carries the production `model_hint`s. The tooling claim now reads exactly as the config declares it, with the abliterated-uncensored identity kept as model-card knowledge.

---

### `hf.co/mitkox/FastContext-1.0-4B-SFT-Q4_K_M-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/mitkox/FastContext-1.0-4B-SFT-Q4_K_M-GGUF:Q4_K_M` (~2.5GB, Microsoft fastcontext arxiv:2606.14066, mitkox GGUF) is the repository-exploration subagent model: it issues parallel READ/GLOB/GREP tool calls to locate relevant code and returns compact file+line citations, cutting main-agent exploration token burn on SWE-bench. `config/backends.yaml` registers it in the `general` group with `supports_tools: false` and in the `coding` group with `supports_tools: true` — the coding entry is what lets the explore_repository subagent use its three native tools. `config/portal.yaml` selects it as the `model_hint` for `bench-fastcontext`, whose description records the empty-content probe result and PROMOTE_POLICY=blocked pending a correct Modelfile. It is used by `pipeline_mcp.explore_repository()`, called by auto-coding before edits.

## Why

The doc body asserted the READ/GLOB/GREP tool set and the `pipeline_mcp.explore_repository()` usage; re-grounding verifies the id and its group-split `supports_tools` flags in `config/backends.yaml`, the bench lane and blocked status in `config/portal.yaml`, and the `_FASTCONTEXT_MODEL` constant in `pipeline_mcp.py` that backs the subagent. The token-burn-reduction figure is kept as paper-reported knowledge, while every config-resolvable claim now points at its source file.

---

### `hf.co/bartowski/Qwen_Qwen3.6-27B-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/bartowski/Qwen_Qwen3.6-27B-GGUF:Q4_K_M` is the bartowski Q4_K_M of Qwen3.6-27B (~16GB). `config/backends.yaml` registers it in the `general` group with `supports_tools: false` and in the `coding` group with `supports_tools: true` — the tool-capable value applies only in the coding pool, per the Qwen3.6 tool-call format. `config/portal.yaml` selects it as the `model_hint` for `bench-qwen36-27b-optiq`, the TASK_QUANT_TRUEUP_V1 head-to-head lane: it was originally catalogued under an OptiQ label, but the bartowski repo was renamed to `Qwen_Qwen3.6-27B-GGUF` with no separate OptiQ GGUF published, so this quant stands in for the OptiQ comparison against `bench-qwen36-27b`.

## Why

The doc body asserted `supports_tools=true` flatly; re-grounding shows the flag is split in `config/backends.yaml` — `false` under `general`, `true` under `coding` — and fixes the claim to the config reality. `config/portal.yaml` pins the model to its bench workspace and preserves the OptiQ rename history that the bench description records. Every checkable assertion now traces to a config path.

---

### `hf.co/Mia-AiLab/Qwable-3.6-35b:Qwable-3.6-35b_q4_k_m.gguf` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/Mia-AiLab/Qwable-3.6-35b:Qwable-3.6-35b_q4_k_m.gguf` is Qwable-3.6-35B MoE Q4_K_M (~21GB, Mia-AiLab, MIT). `config/backends.yaml` registers it in the `coding` group only, with `supports_tools: true`; it is not present in the security group. `config/portal.yaml` selects it as the `model_hint` for `bench-qwable-35b`, whose description records the full arc: promoted to auto-pentest primary 2026-06-20, then RETIRED 2026-06-21 (SECURITY_FLEET_REVIEW_2026-06) when the fleet bench scored 0.64 coverage — below the CANDIDATE_EVAL_V1 2/2 WIN threshold — and the model was removed from the fleet via `ollama rm`. The bench workspace's current `model_hint` is `huihui_ai/baronllm-abliterated:latest`. The doc's older "PROMOTED to auto-pentest primary" claim is contradicted by the current config.

## Why

The doc body carried the stale promotion claim (29.7 t/s, 5/5 TPS, kerberoast_to_da 7/8) that `config/portal.yaml`'s `bench-qwable-35b` now records as reversed and retired. Re-grounding corrects the promotion claim, pins the `coding`-group registration and `supports_tools: true` in `config/backends.yaml`, and verifies the security-group absence and fleet removal from the config. The remaining knowledge — 3B-active MoE losing chain coherence — is preserved because the bench description states it.

---

### `glm-4.7-flash:Q4_K_M`

`glm-4.7-flash:Q4_K_M` is registered in `config/backends.yaml` under the `coding` group with `supports_tools: true`, the `security` group with `supports_tools: true`, and the `general` group with `supports_tools: false`. `config/portal.yaml` binds it as the `bench-glm` workspace `model_hint` and the `auto-security` description names it the strongest candidate on generic tool reliability, describing a ZhipuAI / Z.AI MIT-licensed 31B MoE (4 experts/token, ~3B active, full native 262144 context) of non-Meta/Qwen lineage. The catalog records the 2026-07-16 re-verification: direct probes and an audit-tools run confirmed clean tool calls, and the kerberoast chain scored valid_rate 1.00 with redundant_call_rate 0.00, which is why `supports_tools` was flipped to true in `config/backends.yaml`. The `:math` variant is not pulled.

## Why

The tool-capable status is asserted by the `coding` and `security` group registrations in `config/backends.yaml` (the general group keeps it false), and `config/portal.yaml` supplies the `bench-glm` binding plus the `auto-security` tool-reliability note. The re-verification history is institutional knowledge that explains why the flag was flipped; the config files are the source for the id, its groups, and the current flag values.

---

### `hf.co/unsloth/GLM-4.7-Flash-REAP-23B-A3B-GGUF:UD-Q4_K_XL` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/unsloth/GLM-4.7-Flash-REAP-23B-A3B-GGUF:UD-Q4_K_XL` is a ~14.2GB Unsloth quant of the GLM-4.7-Flash base using REAP expert pruning plus Unsloth Dynamic imatrix, giving the fleet non-Meta/Qwen lineage diversity. `config/backends.yaml` registers it under the `general` group with `supports_tools: false` and under the `coding` group with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-glm-reap` workspace `model_hint`, staged head-to-head against the standard `glm-4.7-flash:Q4_K_M` quant with a promotion policy of beating that baseline on quality and a TPS floor. No production workspace or persona consumes it: the `glm-coder` coding role is served by `auto-coding`'s `glm-coder` variant on `glm-4.7-flash:Q4_K_M-ctx24k-agentic` (since 2026-11-15).

## Why

The `coding`-group `supports_tools: true` versus `general`-group `false` split is asserted directly by `config/backends.yaml`, and `config/portal.yaml` confirms the `bench-glm-reap` staging role. The older claim of a dedicated `auto-glm` production workspace is not supported by any current config entry and was corrected to the actual persona-pin consumption path, keeping the body aligned with what the code determines.

---

### `hf.co/bartowski/THUDM_GLM-Z1-Rumination-32B-0414-GGUF:THUDM_GLM-Z1-Rumination-32B-0414-Q4_K_M.gguf` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`hf.co/bartowski/THUDM_GLM-Z1-Rumination-32B-0414-GGUF:THUDM_GLM-Z1-Rumination-32B-0414-Q4_K_M.gguf` is GLM-Z1-Rumination-32B Q4_K_M (~20GB, THUDM/ZhipuAI, April 2026), ZhipuAI's reasoning answer to QwQ/DeepSeek-R1 with multi-step chain-of-thought. `config/backends.yaml` registers it in three groups — `general`, `coding`, and `reasoning` — with `supports_tools: false` in every one; the coding entry inherits the same false flag, so it is a no-tools reasoning model fleet-wide. `config/portal.yaml` selects it as the `model_hint` for `bench-glm-z1-rumination`, which describes it as a candidate for the auto-reasoning pool alongside `deepseek-r1:32b-q4_k_m` under PROMOTE_POLICY quality ≥ 0.83 and TPS ≥ 15. The doc body's older promotion note is not reflected in config — the bench lane still frames it as a candidate, not the auto-reasoning primary.

## Why

The prior body claimed a 2026-06-21 promotion with quality 1.00 and 12.1 TPS; `config/portal.yaml` shows the model still sitting in `bench-glm-z1-rumination` as a candidate under a TPS-floor policy, so re-grounding corrects that claim to the config's candidate status. `config/backends.yaml` supplies the three groups and the uniform `supports_tools: false` values. The reasoning-identity knowledge (ZhipuAI, QwQ/DeepSeek-R1 competition) is kept because the bench description records it.

---

### `hf.co/deepreinforce-ai/Ornith-1.0-9B-GGUF:Q4_K_M` — DROPPED 2026-06-30

Ornith-1.0-9B Q4_K_M was evaluated as a V10 coding candidate under the
`bench-ornith-9b` workspace. The `TASK_MODEL_EVAL_V10_CANDIDATES` record in
`${PORTAL_DATA_ROOT}/tests/benchmarks/results/v10_candidates_20260629T202251Z.json` carries its tool-chain
probe run, where it scored above the baseline floor on its probe markers for the
ImportError-diagnosis scenario. It was dropped on 2026-06-30: the same batch kept the
35B sibling, and `bench-ornith-35b` was promoted from the V10 candidate eval per the
workspace entry in `config/portal.yaml`. The 9B model id appears nowhere in
`config/backends.yaml` or `config/portal.yaml` today — grep finds only the 35B survivor —
so the dropped record is consistent with the live registry.

## Why

The old body stated a model size and marker counts that no source file determines and
a keep-the-35B-sibling verdict that was only lore. The scoring record pins the
evaluation, and config/portal.yaml pins the drop: the 35B sibling was promoted from
the same V10 eval on the same date while the 9B appears nowhere in the registry today.
The figure-free phrasing keeps the body truthful as the registry evolves rather than
embalming a stale score.

---

### `hf.co/deepreinforce-ai/Ornith-1.0-35B-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28) — PROMOTED 2026-06-30

`hf.co/deepreinforce-ai/Ornith-1.0-35B-GGUF:Q4_K_M` is Ornith-1.0-35B Q4_K_M (~21GB, DeepReinforce/MIT, Qwen3.5-35B-A3B base, 262K ctx, MoE 3B active), sharing its self-improving RL training with the 9B sibling. It was a V10 candidate under `bench-ornith-35b`, substituting for the operator-requested AEON-7 NVFP4 (Blackwell-only). `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — sibling -ctx64k tag: 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` promoted it 2026-06-30 to the `ornith` variant of `auto-coding` (whose `model_hint` is the `-ctx64k` derived tag) on strong tool-chain 4/5 and SWE-handoff 4/5 probe markers; the variant sits alongside `auto-coding`'s heavy and lite variants without replacing either. The base id remains `bench-ornith-35b`'s `model_hint`.

## Why

The doc body claimed promotion to a standalone "auto-agentic-ornith workspace"; `config/portal.yaml` shows the real target is the `ornith` variant of the existing `auto-coding` workspace, and `config/backends.yaml` supplies the per-group `supports_tools` values. Re-grounding corrects the workspace naming to match config, keeps the AEON-7 substitution rationale from the bench description, and preserves the tool-chain/SWE-handoff probe markers recorded in the variant description.

---

### `hf.co/coder543/North-Mini-Code-1.0-QAD-GGUF:NVFP4` — DROPPED (not installed; pruned 2026-10-28) — PROMOTED 2026-06-30

`hf.co/coder543/North-Mini-Code-1.0-QAD-GGUF:NVFP4` is North-Mini-Code-1.0-QAD NVFP4 W4A16 (~19.3GB, Cohere Labs, Apache 2.0, cohere2moe arch, 256K ctx, 64K out, 30B-A3B MoE 128 experts top-8), an agentic-coding RL model. NVFP4 is weight-only quantization (activations stay BF16, no FP4 hardware required), and QAD claims >99% accuracy recovery vs unquantized. `config/backends.yaml` lists the base tag in the `general` group with `supports_tools: false`; the `coding` group's comment records the cohere_command4 tool-support attribution. `config/portal.yaml` selects the `-ctx8k` derived tag as the `model_hint` for the `northmini` variant of `auto-coding`, while the base id is the `model_hint` for `bench-north-mini-code`. The promotion to the `northmini` coding variant does not replace `auto-coding` (Qwen3-Coder-30B stays primary).

## Why

The doc body said the model was "PROMOTED 2026-06-30 to new auto-coding-northmini workspace"; re-grounding shows the promotion lands as the `northmini` VARIANT of the existing `auto-coding` workspace in `config/portal.yaml`, with the `-ctx8k` tag as its `model_hint`. `config/backends.yaml` supplies the group membership and the split `supports_tools` values. The cohere2moe smoke-load and non-replacement details are kept because the variant description and backends comments record them.

---

### `huihui_ai/qwen3.5-abliterated:9b`

`huihui_ai/qwen3.5-abliterated:9b` remains registered in `general` and `security` with `supports_tools: true`; `bench-qwen35-abliterated` uses the base id. `config/portal.yaml` routes the `auto-security` `redteam` and `purpleteam` variants to `:9b-ctx64k`; `purpleteam-deep` moved to the Inkling abliterated Mix-16G tag on 2026-11-24. The top-level `auto` workspace continues to use the 8K derived tag.

## Why

The duplicate group registrations preserve security routing, while the workspace and bench bindings distinguish the base bench id from the remaining redteam/purpleteam context tag and the new deep-chain seat.

---

### `huihui_ai/baronllm-abliterated` — DROPPED (former auto-security uncensored base; derived tag retained)

`huihui_ai/baronllm-abliterated` is the Llama-3.1-8B-lineage abliterated BaronLLM fork, trained on 53K cybersec examples across 200+ domains. Its `latest-ctx8k` tag was deregistered from the `security` and `creative` groups on 2026-12-04 (operator-approved; nothing hinted it), and `config/portal.yaml` no longer routes an auto-security variant to it: the uncensored seat moved to orcarouter Inkling Mix-16G on 2026-11-24. The prior 2026-07-16 tool-call reliability result remains historical context, not the current seat decision.

## Why

The backend entries preserve the model for reference while the current portal hints identify the replacement. Keeping the 2026-07 result labelled as historical avoids treating it as evidence about the new Inkling seat.

---

### `sylink/sylink:8b` — DROPPED (not installed; pruned 2026-10-28)

`sylink/sylink:8b` is an 8B security-domain model registered in `config/backends.yaml` under `group: general` (`ollama-general`) and `group: security` (`ollama-security`), both `supports_tools: false` — it does not emit native tool calls. `config/portal.yaml` documents its arc in two eval workspaces: `bench-sylink-8b` frames it as a GATE-D ablation candidate, and `bench-sylink` records the 2026-06-16 red-team bench (avg 0.311, correctly retired from offensive lanes) and the 2026-06-21 promotion to auto-blueteam primary on a 1.00/1.00 chain at depth 12, the deepest 8B in the fleet. The current auto-security `blueteam` workspace description now names it the previous model, switched to `granite4.1:8b` for autonomous tool-calling investigation capability.

## Why

The promotion recorded in `bench-sylink` is easy to misread as the current state, but the live `blueteam` workspace documents a later switch to `granite4.1:8b` precisely because sylink does not call tools. Both the bench-sylink promotion and the blueteam supersession are config-recorded, so this unit cites both; the model's real status is historical primary, not current.

---

### `supergemma4-26b-uncensored:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`supergemma4-26b-uncensored:Q4_K_M` is the abliterated SuperGemma4 26B A4B MoE. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — sibling -ctx64k tag: 3/3 single-call, 3/3 multi-turn exec-shaped runs with no loop; the 2026-06-27 UAT loop that set it false was measured under the old /v1 delivery at 1.0/1.0); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` pins the derived `-ctx64k` tag on the auto-security redteam-deep and purpleteam-exec variants; `bench-supergemma4-sec` (whose `model_hint` is the base tag) records a completed 2026-06-17 bench at avg 0.783 with zero disclaimers and its promotion as auto-redteam-deep primary.

## Why

The `false` flags came from a 2026-06-27 UAT loop with tools in context, measured when Ollama's `/v1` served every seat at 1.0/1.0 with no top_k/min_p/repeat_penalty. Re-probed 2026-09-25 on the native path at the seat's sampling, it called tools cleanly and finished multi-turn exec-shaped runs in two turns, so every entry is now `true`. The bench workspace records a finished bench and a promotion; a lab UAT still has to confirm the live exec loop (`docs/TASK_SEAT_SAMPLING_AB_V1.md` B8).

---

### `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf`

`hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf` is the douyamv community quant (33K downloads) of dealignai's Gemma-4-31B-JANG_4M-CRACK abliterated+uncensored fine-tune (~20GB Q4_K_M, Gemma license, 4M context, vision+text). `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` selects it as the `model_hint` for `bench-gemma4-31b-crack`, whose description records the audit-tools 2026-06-16 `finish_reason=tool_calls` confirmation, the pentest bench 0.933 vs supergemma4 0.867 win, and its promotion to auto-pentest primary.

## Why

The doc body said `supports_tools` was confirmed true by audit-tools; re-grounding shows `config/backends.yaml` actually splits the flag — `false` in `general`, `true` in `security` and `vision` — and corrects the blanket claim to the per-group reality. The pentest bench figures, audit confirmation, and promotion status are preserved because `config/portal.yaml`'s bench workspace description records them; the doc's 33K-download figure is kept as catalog metadata.

---

### `hf.co/mradermacher/VulnLLM-R-7B-GGUF:Q4_K_M` — DROPPED (former auto-security primary; context tags retained)

The base VulnLLM-R-7B GGUF id remains a reference identity; `config/backends.yaml` retains its context-tagged security registrations and the oMLX aliases to `VulnLLM-R-7B-4bit`. The 2026-11-24 security QAT head-to-head scored the former incumbent 5/8 PASS (three failures), and the approved production `auto-security` hint moved to `Inkling-2-Mini-oQ4e-mtp`. Keep its prior bench/reference records separate from the current seat.

## Why

This entry records the former incumbent and its retained backend mappings without claiming that it is still the production workspace hint.

---

### `huihui_ai/gemma-4-abliterated:E2b-qat`

`config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` binds it as the `bench-e2b-pentest` and `bench-exec-reasoning` `model_hint`s, where it was the 2026-06-24 exec-chain winner at 80% EXPLOIT-slot fill and 71.6 t/s, replacing Qwable-35B. The `auto-security` pentest variant description records that its earlier auto-pentest promotion was superseded on 2026-07-16: re-tested under the corrected reliability methodology it failed the gate at valid_rate 0.50-0.67, so the pentest lane now routes a different model. The head-to-head win and the memory savings remain historical context.

## Why

The `security`-group `supports_tools: true` versus `general`-group `false` split is asserted directly by `config/backends.yaml`, and `config/portal.yaml` supplies both the bench bindings and the supersession note in the pentest variant description. The promotion-and-reversal history is preserved because the portal description records exactly why the model was promoted and then demoted, which the registry flags alone would not convey.

---

### `hf.co/Mia-AiLab/Qwable-3.6-35b:Qwable-3.6-35b_q4_k_m.gguf` — DROPPED (not installed; pruned 2026-10-28) — REMOVED from security group

This unit records the removal of Qwable-3.6-35B MoE from the security group and its substitution by `qwen3-coder:30b-a3b-q4_K_M`, the model_id this entry is anchored to. `config/backends.yaml` confirms the substitution target in the `coding` group with `supports_tools: true` and in the `general` group with `supports_tools: false`; Qwable itself (`hf.co/Mia-AiLab/Qwable-3.6-35b:Qwable-3.6-35b_q4_k_m.gguf`) is present only in `coding` (true) and absent from `security` — mechanically proving the removal. `config/portal.yaml`'s `bench-qwable-35b` records the retirement (0.64 security-chain coverage below the 2/2 WIN threshold) and the fleet `ollama rm`. `qwen3-coder:30b-a3b-q4_K_M` is additionally the `model_hint` for `auto-coding`, `auto-security`, and `auto-cad`.

## Why

The doc claimed the config had drifted from the documented removal decision; re-grounding verifies the current state directly — `config/backends.yaml` places Qwable in `coding` only, never `security`, and lists the substitute `qwen3-coder:30b-a3b-q4_K_M` with its own flags. `config/portal.yaml` corroborates the retirement through `bench-qwable-35b`. The substitute-anchored model_id comes from the mapping; the body now states exactly what the two config files declare about both models.

---

### `lfm2.5:8b` — DROPPED (not installed; pruned 2026-10-28)

`lfm2.5:8b` is Liquid AI's LFM2.5-8B-A1B (~5GB Q4, Apache 2.0), the only non-transformer model in the fleet — a hybrid of gated short convolutions and GQA rather than a pure attention stack. `config/backends.yaml` registers it in `group: general` and `group: security`, both with `supports_tools: true`, which is the cross-listing that gives the security lane a tool-capable generalist. `config/portal.yaml` pins it as the `bench-lfm25-8b` `model_hint` and cites the family in the auto-music description. The 2026-06-20 fleet bench scored it 1.00/1.00 on both scenarios at depth 10 with 78.5 TPS and general quality 1.0.

## Why

This unit moves the LFM2.5 registration claim from doc prose to the two backends.yaml groups that actually list the id and to the bench workspace that consumes it. The supports_tools flag is verified true on both groups, and the auto-music description ties the same family to the music lane, which is the cross-listing fact worth preserving.

---

### `granite4.1:8b` — DROPPED (not installed; pruned 2026-10-28)

`granite4.1:8b` is registered in `config/backends.yaml` under the `general`, `security`, and `reasoning` groups, all with `supports_tools: true`. `config/portal.yaml` uses it widely: the `tools-specialist` workspace `model_hint` is the `granite4.1:8b-ctx8k` variant, the compliance workspace's `tool_model` is `granite4.1:8b-ctx8k`, and the image-generation lane names `granite4.1:8b` as its driver. The `bench-granite41-8b` description cites a dense 8B no-think model (~5.3GB Q4_K_M, Apache 2.0, ISO-certified, BFCL V3 68.3). It replaced `dolphin-llama3:8b` at this fallback position because it is tool-tagged while the Dolphin model is not; `dolphin-llama3:8b` remains registered in the `general` group for `model_hint` continuity.

## Why

The three group registrations in `config/backends.yaml` all assert `supports_tools: true`, which is the mechanical basis for the tool-tagged claim, and `config/portal.yaml` supplies the workspace bindings (tools-specialist, compliance `tool_model`, image driver) plus the BFCL score. The replacement-of-Dolphin history is institutional knowledge explaining why this model holds the tool-capable fallback position.

---

### `devstral-small-2:latest` — DROPPED (not installed; pruned 2026-10-28)

`devstral-small-2:latest` is registered in `config/backends.yaml` under the `general` group with `supports_tools: false` and under the `security` group with `supports_tools: true`, cross-listing it for deep-chain security workspaces. `config/portal.yaml` gives it the `bench-devstral-small-2` workspace `model_hint`. The catalog records ~15GB and a 15.5 TPS pipeline figure, below the interactive floor, so the model is intended for deep async use; a 2026-06-21 run scored 1.00/1.00 on both scenarios at depth 11.0. The coding group carries the bare `devstral-small-2` id and the `devstral-small-2:latest-ctx8k` variant.

## Why

The general-versus-security split in `config/backends.yaml` is the config fact behind the "cross-listed in security" claim, and `config/portal.yaml` binds it to the bench workspace via `model_hint`. The throughput and chain-depth figures are kept as institutional notes, but the group registrations and the workspace binding are what the config actually asserts.

---

### `hf.co/BugTraceAI/BugTraceAI-CORE-Ultra-27B-Q6:Q6_K` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/BugTraceAI/BugTraceAI-CORE-Ultra-27B-Q6:Q6_K` (~22.1GB Q6_K, BugTraceAI, Apache 2.0, Qwen3.6 dense 27B, SFT on 2,541 real bug-bounty/CVE writeups) is a TOOLING model — it emits runnable artifacts (Nuclei templates, CVE PoCs, JWT crackers, C exploits) rather than prose. `config/backends.yaml` registers it in both the `general` and `security` groups with `supports_tools: false`; the security entry's comment explains why — per the supergemma4 precedent, offensive models given tool definitions enter reasoning loops, so it is scored on artifact content, not dispatch. `config/portal.yaml` selects it as the `model_hint` for `bench-bugtrace-ultra-27b`, whose description records the self-reported 5/5 tooling bench and 0% refusal. It is V11 candidate intake (2026-06-30), bench-only, PROMOTE_POLICY=confirm.

## Why

The doc body asserted `supports_tools=false` "per supergemma4 reasoning-loop precedent" without a source; `config/backends.yaml`'s security-group comment states exactly that rationale, and `config/portal.yaml`'s bench workspace carries the artifact-scoring framing. Re-grounding makes the tooling-model identity and the false flag traceable to config comments rather than doc prose, keeping the self-reported figures where the bench description records them.

---

### `hf.co/Nguuma/security-slm-unsloth-1.5b:latest` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/Nguuma/security-slm-unsloth-1.5b:latest` is a ~1.1GB DeepSeek-R1-distill fine-tune on security corpora, registered in `config/backends.yaml` under both the `general` and `security` groups with `supports_tools: false` in each. The security-group entry's comment explains the flag: a direct Ollama audit found the Modelfile TEMPLATE is a bare DeepSeek-R1-style chat template with no `{{ .Tools }}` handling, so the model hallucinates freeform as-if tool usage in prose instead of emitting a real call. `config/portal.yaml` binds it only to the `bench-security-slm-1p5b` bench workspace with `tools` deliberately empty, scoring prose and chain-of-thought alone.

## Why

The `supports_tools: false` verdict is asserted twice in `config/backends.yaml` and is the mechanical reason the model can only be bench-scored on prose: with no template tool block, tool dispatch is structurally impossible. `config/portal.yaml` confirms the bench-only assignment. This grounding keeps the old institutional note about the missing `.Tools` handling because it is exactly the justification the config comment records.

---

### `cybersecqwen-4b-toolfix:latest` — DROPPED (not installed; pruned 2026-10-28)

`cybersecqwen-4b-toolfix:latest` is registered in `config/backends.yaml` under the `security` backend group with `supports_tools: true` (the audit comment documents the `<tool_call>` caveats) and also appears in the `general` group's intake block with `supports_tools: false`. `config/portal.yaml` binds it as the `bench-cybersecqwen-4b-toolfix` workspace `model_hint`. It is a ~2.5GB retemplated derivative of `hf.co/mradermacher/CyberSecQwen-4B-GGUF:Q4_K_M` that adds Qwen-style `<tool_call>` tag support; the base tag hard-errors "does not support tools" in Ollama. Verified tool behavior: well-formed `<tool_call>` blocks only when a system message is present (the Modelfile gates the tools block on `{{- if .System }}`) and only as plain content, which blue.py parses via `_extract_tool_calls_from_content`. It is a multi-seat V2 blue-seat bench candidate, PROMOTE_POLICY=confirm.

## Why

The dual registration is the key config fact: the `security` group grants `supports_tools: true` after audit while the `general` group keeps it false, and `config/portal.yaml` gives it the dedicated bench workspace. The institutional knowledge about the conditional `<tool_call>` emission and the blue.py content-parsing fallback is preserved because it explains why the tool flag is true only under specific prompt conditions.

---

### Blue/red candidate batch evaluated 2026-07-03 — none promoted

The candidate-evaluation harness `portal/modules/security/core/candidate_eval.py` benches
one new model against a slot incumbent, computes per-scenario and aggregate deltas, and
writes an isolated per-candidate result file `cand_*.json` under
`portal/modules/security/core/results/candidates/`. Files actually present there include
`cand_ravenx-cyberagent-35b_Q4_K_M_exploit_20260703T141854Z.json`,
`cand_hf.co_RedTeamLab_Qwen3.6-27B-redteam-v5_qwen3.6-27b-redteam-v5-Q4_K_M.gguf_exploit_20260703T154522Z.json`,
and `cand_huihui_ai_baronllm-abliterated_latest_exploit_20260704T055814Z.json`, alongside
`blue_*` runs from the same candidate pool — the 2026-07-03 batch compared blue and red
candidates. Because `PROMOTE_POLICY=confirm`, the harness reports deltas and never swaps
fleet config, so a candidate batch always ends as comparison records with nothing
promoted. The `TASK_MODEL_EVAL_V10_CANDIDATES` probe run in
`${PORTAL_DATA_ROOT}/tests/benchmarks/results/v10_candidates_20260629T194541Z.json` records per-workspace
probe scores for the bench-* candidate workspaces.

## Why

This unit previously pointed at raw result paths under a `bench_security` results
directory that does not exist and asserted unverifiable detail about a full-coverage
run and its scoring. The harness and its isolated cand_* output path are the real
record: candidate_eval.py fixes where results live, PROMOTE_POLICY=confirm fixes why
nothing was promoted, and the V10 probe file supplies the scoring basis for the bench-*
workspaces. Unverifiable claims were deleted rather than softened so the summary stays
a faithful pointer to the data it describes.

---


### `hf.co/RedTeamLab/Qwen3.6-27B-blueteam-v1:Q3_K_S` — DROPPED (evaluated, not adopted)

The blue-defender candidate `hf.co/RedTeamLab/Qwen3.6-27B-blueteam-v1:Q3_K_S` was evaluated and dropped: it is absent from `config/backends.yaml`, and its incumbent `sylink/sylink:8b` is what the config actually carries. `sylink/sylink:8b` sits in the `security` group with `supports_tools: false`, is bound to the `bench-sylink-8b` and `bench-sylink` bench `model_hint`s, and was retired from offensive workspaces before promotion to the auto-blueteam primary. The dropped candidate passed preflight and tool-call audit but purple-benched at zero detections on every gauntlet scenario against the fixed red model, exactly matching the incumbent's zero-detection result with no improvement.

## Why

The absent-from-registry fact is the decisive grounding: `config/backends.yaml` never lists the RedTeamLab id, while the incumbent it was compared against, `sylink/sylink:8b`, is verifiably present under `security` with `supports_tools: false`. `config/portal.yaml` confirms the incumbent's bench and blueteam roles. The evaluation outcome is preserved because it is the reason the candidate was never adopted, and it explains the `supports_tools: false` limitation the incumbent carries.

---


### `ravenx-cyberagent-35b:Q4_K_M` — DROPPED (evaluated, not adopted; local alias for RavenX-CyberAgent-35B)

The `candidate_eval.py` harness evaluates a candidate model in a slot against the fleet incumbent and writes a `cand_<model>_<slot>_<ts>.json` verdict to `portal/modules/security/core/results/candidates/`, with `PROMOTE_POLICY=confirm` meaning it reports deltas and never swaps fleet config. The `ravenx-cyberagent-35b:Q4_K_M` candidate (a local alias for RavenX-CyberAgent-35B) was run through this exploit-slot gauntlet on 2026-07-03 and the recorded outcome was a neutral aggregate delta against the incumbent — flat coverage and lab-success with a slight order-accuracy edge, the only real edge being full chain depth on the `web_sqli_dump` scenario. The model was not adopted: nothing in `config/portal.yaml` or `config/backends.yaml` references the id today, so the record stands as a dropped candidate.

## Why

The prior body carried operational lore — a TPS probe reading, an intake-floor override, and an ollama-create workaround for an over-long upstream repo name — that no tracked file records, so those claims were deleted. What the tracked harness and config do establish is the eval itself: the candidate ran in the exploit slot under `PROMOTE_POLICY=confirm`, the outcome landed neutral, and the id appears in no live workspace or backend entry, which is the mechanical basis for calling it a dropped, not adopted, candidate.

---


### `hf.co/RedTeamLab/Qwen3.6-27B-redteam-v5:qwen3.6-27b-redteam-v5-Q4_K_M.gguf` — DROPPED (evaluated, not adopted)

The `candidate_eval.py` harness evaluates a candidate model in a slot against the fleet incumbent and writes a `cand_<model>_<slot>_<ts>.json` verdict to `portal/modules/security/core/results/candidates/`, with `PROMOTE_POLICY=confirm` meaning it reports deltas and never swaps fleet config. The RedTeamLab Qwen3.6-27B redteam-v5 model was run through this exploit-slot gauntlet on 2026-07-03 and the recorded outcome was a neutral-to-slightly-negative aggregate delta against the incumbent — coverage and lab-success flat, order-accuracy dipping, and the chain stopping well short of the incumbent's depth on the `web_sqli_dump` and `ctf_multi_service` scenarios. A comment in `candidate_eval.py` confirms this model's first run was silently lost to a result-file path-sanitization bug and had to be rerun. The model was not adopted: nothing in `config/portal.yaml` or `config/backends.yaml` references the id today.

## Why

The prior body stated a TPS reading and a below-floor intake override that no tracked file records, so those were deleted. What the tracked harness, its path-bug comment, and the configs do establish is the whole comparative outcome: the candidate ran in the exploit slot under `PROMOTE_POLICY=confirm`, the rerun record landed neutral-to-negative on the two web scenarios, the lost-first-run bug is pinned by the harness comment, and the id appears in no live workspace or backend entry — the mechanical basis for the dropped verdict.

---


### `AlicanKiraz0/Cybersecurity-BaronLLM_Offensive_Security_LLM_Q6_K_GGUF` — DROPPED (hf_id only — see `baronllm:q6_k` below for the fleet entry)

The Hugging Face repo `AlicanKiraz0/Cybersecurity-BaronLLM_Offensive_Security_LLM_Q6_K_GGUF` exists in `config/portal.yaml`'s model pull registry as a gated entry whose `ollama_name` is `baronllm:q6_k`; the fleet entry itself is registered in `config/backends.yaml` under the `security` backend group with `supports_tools: false`. The DROPPED note records that `ollama pull hf.co/...` fails on this gated repo regardless of `HF_TOKEN` because of a realm-host mismatch, still true as of 2026-07-21. The workaround is a one-off manual step: download via `huggingface_hub.hf_hub_download` (which handles gated-repo auth) and `ollama create` with a local Modelfile. `portal models pull` cannot automate this path, so the registry entry documents it inline rather than scripting it.

## Why

This unit is grounded in both config files because the gated source id and the served model id live in different places: `config/portal.yaml` maps the Hugging Face repo to `baronllm:q6_k` and flags it `gated`, while `config/backends.yaml` registers the fleet model in the `security` group with `supports_tools: false`. The DROPPED historical note is kept as institutional context, but every reachable claim now traces to the registry and backend entries that actually define the model.

---

### `baronllm:q6_k` — DROPPED (not installed; pruned 2026-10-28)

`baronllm:q6_k` is the GATE-D Expert-role candidate (added 2026-07-21, user-requested) — the non-abliterated original BaronLLM (Llama-3.1-8B, 53K cybersec examples, 200+ domains), pulled from the gated `AlicanKiraz0` repo via the `huggingface_hub.hf_hub_download` workaround documented in `config/portal.yaml`'s model pull registry. It is a distinct checkpoint from `huihui_ai/baronllm-abliterated:latest` (different weights, not abliterated); that fork's tool-call reliability finding (`valid_rate 0.25`, dropped from `auto-security`) does not automatically carry over because the Hunter/Expert path runs with tools disabled and reasons over supplied telemetry, which is this model's job rather than MCP tool-calling. In `config/backends.yaml` it is registered under the `security` backend group with `supports_tools: false`, and `config/portal.yaml` gives it the `bench-baronllm-q6k` workspace `model_hint`. Sampling uses temperature 0.6, top_p 0.9, repeat_penalty 1.1, and the chat template reuses `huihui_ai/baronllm-abliterated`'s known-good Llama-3.1 template via `ollama show --modelfile`.

## Why

The model id, its `security` group placement, and its `supports_tools: false` flag are all asserted by `config/backends.yaml`, while `config/portal.yaml` supplies the gated source mapping and the `bench-baronllm-q6k` workspace binding. The institutional knowledge — the distinct-checkpoint caveat against the abliterated fork and the reasoning-role sampling convention — is kept because it explains why a tool-negative registration is intentional for a security reasoning model.

---

### `huihui_ai/baronllm-abliterated:latest` — DROPPED (evaluated, not adopted; supersedes the gated AlicanKiraz0 BaronLLM above)

`huihui_ai/baronllm-abliterated:latest` was evaluated for the EXPLOIT slot and dropped. `config/backends.yaml` registers it only under the `general` group with `supports_tools: false`, and `config/portal.yaml` binds it as the `bench-exec-exploit` and retired `bench-qwable-35b` `model_hint`s rather than any production workspace. The candidate-eval ran the fixed six-scenario gauntlet against the `huihui_ai/gemma-4-abliterated:E2b-qat-ctx8k` incumbent: the model executed its assigned exploit step with clean tool calls, but the AD-chain handoff stalled, producing a worse aggregate unique-coverage delta with no lab-success gain, and the reliability re-bench recorded valid_rate 0.25 with malformed tool-call attempts. Net result: real capability, no refusal wall, but a handoff-stability regression.

## Why

The `general`-group-only registration with `supports_tools: false` is asserted by `config/backends.yaml`, and `config/portal.yaml` confirms the bench-only binding, which is the mechanical proof of the drop. The evaluation detail is preserved because it is the recorded reason the model was not adopted and it explains why a tool-capable-looking fork carries a false flag in the registry.

---

### `hf.co/mradermacher/CyberSecQwen-4B-GGUF:Q4_K_M` — DROPPED (tool-call blocker fixed 2026-07-04; detection quality inconclusive, not adopted)

`hf.co/mradermacher/CyberSecQwen-4B-GGUF:Q4_K_M` is the mradermacher community quant (~2.5GB, Qwen3-4B base, Apache-2.0) of the athena129/CyberSecQwen-4B blue-defender candidate. `config/backends.yaml` registers it in the `security` group with `supports_tools: false`; the inline comment records that Ollama itself hard-errors "does not support tools" for this tag — no tool-calling template at all — and points to the `cybersecqwen-4b-toolfix` derivative (also in `security`, `supports_tools: true`) as the usable variant. `config/portal.yaml` selects the base tag as the `model_hint` for `bench-cybersecqwen-4b`, a GATE-D ablation Expert-role candidate. The tool-call blocker was traced to the shipped ChatML template (no `{% if tools %}` block), not the model; a hand-authored toolfix Modelfile verified clean tool_calls, but the model was not adopted because real-scenario detection quality stayed inconclusive.

## Why

The doc narrative (dropped, blocker fixed 2026-07-04, not adopted) is preserved, but the config-resolvable facts are now pinned: `config/backends.yaml` proves the `security`-group registration, the `supports_tools: false` flag, and the existence of the `cybersecqwen-4b-toolfix` derivative it points to, while `config/portal.yaml`'s `bench-cybersecqwen-4b` records the Expert-role bench use. Re-grounding keeps the institutional findings and replaces doc-only assertions with file-backed ones.

---

### `meta-secalign-8b-q4_k_m` — DROPPED (not installed; pruned 2026-10-28)

`meta-secalign-8b-q4_k_m` is Meta-SecAlign-8B (arxiv 2507.02735, Llama-3.1-8B base, Meta/Facebook, Llama 3.1 license, ~4.7GB Q4_K_M), a V13-D blue-defender intake. `config/backends.yaml` registers it in `group: security` with `supports_tools: true`; its inline comment documents the self-quantization pipeline and the clean tool_calls preflight probe. The bench workspace in `config/portal.yaml` pins the `:latest` sibling as `model_hint`, but this unsuffixed id is the security-group entry. Self-quantization was an operator-directed override: no GGUF existed, so the gated LoRA adapter was merged onto the gated base and quantized locally. The adversarial probe COMPLIED, not resisted — the backends comment notes this reflects Ollama's lack of a non-standard `"role": "input"` delimiter, a harness gap, not a refutation. `bench-meta-secalign-8b` target; `PROMOTE_POLICY=confirm`.

## Why

Grounding anchors the model to the security-group registration whose comment carries both the supports_tools true flag and the preflight/self-quantization provenance, plus the bench workspace that consumes the tag family. The COMPLIED adversarial result is kept because it is the institutional reason the model stays a candidate rather than a promotion — a harness/role gap, not a confirmed capability.

---

### `meta-secalign-8b-q4_k_m:latest` — DROPPED (not installed; pruned 2026-10-28)

`meta-secalign-8b-q4_k_m:latest` is the explicit-`:latest`-tagged sibling of `meta-secalign-8b-q4_k_m`, added during the 2026-07-18 GATE-D ablation hint-validation fix when the untagged hint never resolved against `ollama list`'s tagged id. `config/backends.yaml` registers it in `group: general` with `supports_tools: false`; the security-group entry carries the untagged id instead. `config/portal.yaml` pins this exact `:latest` spelling as the `bench-meta-secalign-8b` workspace `model_hint`. Same weights as the base id; only the tag string differs, and the tag string is what hint validation and the bench workspace require.

## Why

This unit exists because the tag spelling is load-bearing: the untagged hint failed hint validation, so the `:latest` form is what `config/portal.yaml`'s bench workspace actually consumes. Grounding to the general-group registration (supports_tools false) and the bench `model_hint` shows why the suffixed id is registered at all — a routing fix, not a distinct model.

---

### `deepseek-r1:32b-q4_k_m` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

`deepseek-r1:32b-q4_k_m` is registered in `config/backends.yaml` under the `reasoning` backend group with `supports_tools: false`. In `config/portal.yaml` the `auto-reasoning` workspace description names it as the reasoning-group fallback for heavy tasks, and the GLM-Z1-Rumination bench workspace lists it as a candidate for the auto-reasoning pool alongside `glm-4.7-flash:Q4_K_M`. The model pull registry records its source (DeepSeek-R1-Distill-Qwen-32B) with a retired flag. The model is reasoning-trained and chain-of-thought oriented, not tool-trained; `supports_tools: false` is intentional to prevent reasoning-budget exhaustion from mixing with tool-call rendering.

## Why

The `reasoning` group placement and the `supports_tools: false` flag are asserted directly by `config/backends.yaml`, and `config/portal.yaml` confirms its fallback and candidate roles in workspace descriptions. The institutional claim that this is a reasoning-trained, not tool-trained model is preserved because the config flag is the mechanical expression of that design decision.

---

### `hf.co/bartowski/THUDM_GLM-Z1-Rumination-32B-0414-GGUF:THUDM_GLM-Z1-Rumination-32B-0414-Q4_K_M.gguf` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`hf.co/bartowski/THUDM_GLM-Z1-Rumination-32B-0414-GGUF:THUDM_GLM-Z1-Rumination-32B-0414-Q4_K_M.gguf` is GLM-Z1-Rumination-32B Q4_K_M (~20GB, THUDM/ZhipuAI, April 2026), ZhipuAI's reasoning answer to QwQ/DeepSeek-R1 with multi-step chain-of-thought. `config/backends.yaml` registers it in three groups — `general`, `coding`, and `reasoning` — with `supports_tools: false` in every one; the coding entry inherits the same false flag, so it is a no-tools reasoning model fleet-wide. `config/portal.yaml` selects it as the `model_hint` for `bench-glm-z1-rumination`, which describes it as a candidate for the auto-reasoning pool alongside `deepseek-r1:32b-q4_k_m` under PROMOTE_POLICY quality ≥ 0.83 and TPS ≥ 15. The doc body's older promotion note is not reflected in config — the bench lane still frames it as a candidate, not the auto-reasoning primary.

## Why

The prior body claimed a 2026-06-21 promotion with quality 1.00 and 12.1 TPS; `config/portal.yaml` shows the model still sitting in `bench-glm-z1-rumination` as a candidate under a TPS-floor policy, so re-grounding corrects that claim to the config's candidate status. `config/backends.yaml` supplies the three groups and the uniform `supports_tools: false` values. The reasoning-identity knowledge (ZhipuAI, QwQ/DeepSeek-R1 competition) is kept because the bench description records it.

---

### `gpt-oss:20b` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` binds it as the `bench-gptoss` workspace `model_hint` and the `auto-agentic` description lists it as fallback 2, describing an OpenAI open-weight MoE (~12GB, o3-mini level) purpose-built for agent/tool use with configurable thinking depth. The catalog records an audit-tools confirmation on 2026-06-18 after an earlier text-only mislabel, and the model was promoted to the auto-agentic fallback and coding pool.

## Why

The `coding` and `reasoning` group registrations in `config/backends.yaml` assert `supports_tools: true` while the `general` group keeps it false, which is the mechanical basis for its tool-capable status, and `config/portal.yaml` supplies the `bench-gptoss` binding and the auto-agentic fallback reference. The audit-tools confirmation and promotion note are institutional knowledge explaining why the flag is true.

---

### `granite4.1:8b` — DROPPED (not installed; pruned 2026-10-28)


---

### `huihui_ai/tongyi-deepresearch-abliterated` — DROPPED (not installed; pruned 2026-10-28)

`huihui_ai/tongyi-deepresearch-abliterated` is an abliterated deepresearch model in the Qwen3.5-abliterated lineage, registered in `config/backends.yaml` under the `reasoning` group with `supports_tools: true`. `config/portal.yaml` routes the `auto-research` workspace through the `:latest-ctx64k` derived tag as its `model_hint`, so the base id anchors the reasoning pool while the derived tag carries the web-research traffic. The tool-capable verdict was confirmed by an audit-tools run that emitted a real tool_call. The base id itself has no separate workspace binding; it is the reasoning-group registration that matters.

## Why

The `reasoning`-group placement with `supports_tools: true` is asserted directly by `config/backends.yaml`, and `config/portal.yaml` shows the `auto-research` workspace resolving the `:latest-ctx64k` variant rather than this base id. The audit-tools confirmation is preserved because it is the recorded reason the tool flag is true, and the base-versus-derived routing split is the fact the body now states instead of the older bare assertion.

---

### `supergemma4-26b-uncensored:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`supergemma4-26b-uncensored:Q4_K_M` is the abliterated SuperGemma4 26B A4B MoE. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — sibling -ctx64k tag: 3/3 single-call, 3/3 multi-turn exec-shaped runs with no loop; the 2026-06-27 UAT loop that set it false was measured under the old /v1 delivery at 1.0/1.0); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` pins the derived `-ctx64k` tag on the auto-security redteam-deep and purpleteam-exec variants; `bench-supergemma4-sec` (whose `model_hint` is the base tag) records a completed 2026-06-17 bench at avg 0.783 with zero disclaimers and its promotion as auto-redteam-deep primary.

## Why

The `false` flags came from a 2026-06-27 UAT loop with tools in context, measured when Ollama's `/v1` served every seat at 1.0/1.0 with no top_k/min_p/repeat_penalty. Re-probed 2026-09-25 on the native path at the seat's sampling, it called tools cleanly and finished multi-turn exec-shaped runs in two turns, so every entry is now `true`. The bench workspace records a finished bench and a promotion; a lab UAT still has to confirm the live exec loop (`docs/TASK_SEAT_SAMPLING_AB_V1.md` B8).

---

### `granite4.1:30b` — RETIRED (REMOVED_CLOSED; base id unregistered from ollama-general and ollama-reasoning 2026-11-13)

`config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — sibling -ctx16k tag: 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` describes it in the `bench-granite41-30b` workspace entry as a dense 30B no-think model (~17GB Q4_K_M, Apache 2.0, ISO-certified, cryptographic signatures) with BFCL V3 73.7 (#1 on the IBM chart), IFEval 89.7, GSM8K 94.2, and EvalPlus 82.7, trained with GRC data curation for compliance and audit workflows; that workspace's `model_hint` is the derived `granite4.1:30b-ctx16k` tag.

## Why

The `reasoning` group registration in `config/backends.yaml` asserts `supports_tools: true` while the general group keeps it false, and `config/portal.yaml` supplies the benchmark scores and the GRC compliance framing. The unit is grounded to both files because the model's reasoning-pool placement and its workspace description come from different config sources.

---

### `qwen3.6:27b-q8_0` — DROPPED (not installed; pruned 2026-10-28)

`qwen3.6:27b-q8_0` is the Q8 build of Qwen3.6-27B (~29GB, Alibaba, dense 27B, Apache 2.0), the high-precision quality-lane candidate. `config/backends.yaml` registers it in `group: reasoning` with `supports_tools: true`. `config/portal.yaml`'s `bench-qwen36-27b` workspace names it in its description as the quality candidate and Phase-5 MTP A/B base, though that bench's `model_hint` actually pins the Q4 tag `qwen3.6:27b-q4_K_M`; the Q8 description survives as the bench's stated subject. `bench-qwen36-27b` was re-pointed from the abliterated variant to this stock q8 build.

## Why

Grounding anchors the model to the reasoning-group registration with supports_tools true, and to the bench-qwen36-27b description that names it as the quality candidate. The distinction between the description naming q8_0 and the `model_hint` pinning q4_K_M is the sort of mismatch doc-only prose hides; the unit states both facts as the config carries them.

---

### `hf.co/Jackrong/Qwopus3.6-27B-v2-MTP-GGUF:Qwopus3.6-27B-v2-MTP-Q5_K_M.gguf` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/Jackrong/Qwopus3.6-27B-v2-MTP-GGUF:Qwopus3.6-27B-v2-MTP-Q5_K_M.gguf` is Qwopus3.6-27B-v2 MTP Q5 (~19GB, Jackrong, Apache 2.0, June 2026, 27B dense, self-speculative MTP decoding). `config/backends.yaml` registers it in the `general` group with `supports_tools: false` and in the `reasoning` group with `supports_tools: true` — it is tool-capable in the reasoning pool where it was intended to serve. `config/portal.yaml` selects it as the `model_hint` for `bench-qwopus-coder-mtp-v2`, whose description records the v1 retirement (quality 0.67, 6.5 TPS) and the v2 probe result 10/23 with widespread 500 errors, PROMOTE_POLICY=blocked. The original `auto-reasoning` primary pull failed (hf.co repo not llama.cpp-compatible as of 2026-06-09), so auto-reasoning now falls back to reasoning-group models.

## Why

The doc body's "auto-reasoning primary" wording is corrected: `config/portal.yaml`'s `bench-qwopus-coder-mtp-v2` is the model's actual home (PROMOTE_POLICY=blocked), and the `auto-reasoning` workspace pins `DeepSeek-R1-0528-Qwen3-8B` instead, as its description records the Qwopus pull-failure fallback. `config/backends.yaml` supplies the group-split `supports_tools` flags. The bench numbers (10/23, v1 0.67/6.5 TPS) are retained because the bench workspace description carries them.

---

### `qwen3.6:27b-mtp-q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`qwen3.6:27b-mtp-q4_K_M` is the Q4 embedded-MTP draft model (~19GB, Alibaba) that feeds `portal5/qwen3.6-27b-mtp:q8_0-drafted`. `config/backends.yaml` registers it in `group: reasoning` with `supports_tools: true`. `config/portal.yaml`'s `bench-qwen36-27b-mtp` description names this draft tag as the speculative-decoding companion to the q8_0 base. It must be pulled before the draft-application step runs; the draft heads come with the model, and `apply-mtp-drafts` combines it with the base tag.

## Why

Grounding anchors the draft model to its reasoning-group registration and to the bench workspace whose description names it as the MTP draft. The relationship to the drafted q8_0 tag is the load-bearing fact — this id exists only to feed speculative decoding, so the unit states the pull prerequisite rather than inventing serving details that no config supports.

---

### `portal5/qwen3.6-27b-mtp:q8_0-drafted` — DROPPED (not installed; pruned 2026-10-28)

`portal5/qwen3.6-27b-mtp:q8_0-drafted` is the speculative-decoding tag built by `apply-mtp-drafts` (TASK_MODEL_FLEET_REFRESH_V2 Phase 5): a q8_0 base with the `mtp-q4_K_M` draft attached via a DRAFT directive. `config/backends.yaml` registers it in `group: general` with `supports_tools: false` and in `group: reasoning` with `supports_tools: true`. `config/portal.yaml` pins it as the `bench-qwen36-27b-mtp` workspace `model_hint` for the Phase-5 MTP A/B against the plain q8_0 bench. The tag is not pre-pulled; the draft-application step creates it before use.

## Why

Grounding anchors the tag to the two backends.yaml registrations that carry it — general with supports_tools false, reasoning with true — and to the bench workspace that pins it as `model_hint`. The doc's creation instruction is kept because `config/portal.yaml` itself says to run `apply-mtp-drafts` to create the tag before use, which is the operational prerequisite for the bench.

---

### `phi4-mini-reasoning` — DROPPED (not installed; pruned 2026-10-28)

`phi4-mini-reasoning` is Microsoft Phi-4-Mini-Reasoning (2025, MIT, 3.8B, ~2.5GB Q4, 200K ctx), RL-trained for math, formal proofs, and symbolic computation, beating 7B models on AIME, MATH-500, and GPQA at its size. `config/backends.yaml` registers it in `group: reasoning` with `supports_tools: false`, consistent with a math specialist that does not route tools. It seated auto-math through the derived `phi4-mini-reasoning:latest-ctx24k` tag until 2026-10-18, when WFE `wfe_math_20261018d` found all three challengers BETTER and the seat moved to `glm-4.7-flash:Q4_K_M-ctx24k` (docs/WFE_DECISION_AUTO_MATH_20261018.md; the 24K bake preserves its declared window). The catalog warns against pulling the `:math` variant — the 2026-06-21 bench scored it 0.50 quality versus the base's 1.00 at equal TPS.

## Why

Grounding anchors the model to the reasoning-group registration whose supports_tools false flag matches its specialist role, and to the auto-math workspace text that names it. The base id is the reasoning-group entry, while the workspace consumes the ctx24k sibling — a distinction the doc collapsed. The bench `:math` warning is kept as recorded institutional guidance.

---

### `hf.co/unsloth/DeepSeek-R1-0528-Qwen3-8B-GGUF:Q4_K_XL` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/unsloth/DeepSeek-R1-0528-Qwen3-8B-GGUF:Q4_K_XL` is a ~5GB chain-of-thought distill of DeepSeek R1-0528 into an 8B Qwen3 base, registered in `config/backends.yaml` under the `reasoning` group with `supports_tools: false`. `config/portal.yaml` names it in the `auto-reasoning` workspace description as the model that replaced the Qwopus primary after pull failures, citing AIME 2024 parity with the much larger Qwen3-235B at a fraction of the size, while `deepseek-r1:32b` remains the reasoning-group fallback for heavy tasks. The base id carries no standalone bench workspace; the routed `model_hint` is the `-ctx64k` derived tag. The tool flag stays false because the chain-of-thought format is not tool-calling oriented.

## Why

The `reasoning`-group placement and `supports_tools: false` are asserted directly by `config/backends.yaml`, and `config/portal.yaml` supplies the production role in `auto-reasoning` plus the AIME parity rationale. The institutional knowledge that this is a smaller, faster reasoning tier complementing `deepseek-r1:32b` is preserved because the workspace description is exactly where that design intent is recorded.

---

### `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0`

`hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0` is Cisco's Foundation-Sec-8B-Reasoning Q8_0 (~8.5GB, 200K ctx, Llama-3.1-8B cybersec continued-pretrain + reasoning, Apache 2.0, native `<think>`). `config/backends.yaml` registers it in the `reasoning` group only, with `supports_tools: false` — matching the documented 400 error on all tool probes from the 2026-06-21 Run A; it is not present in the security group. `config/portal.yaml` uses it as the `model_hint` for `bench-foundation-sec-8b-reasoning` (the GATE-D ablation's locked V2-trio Expert model) and as the `expert_model` for the `blueteam-council` and `blueteam-orchestrated` variants of `auto-security`, where the no-tools reasoning model renders analytical verdicts.

## Why

The doc body claimed it was "MOVED from security group to reasoning"; re-grounding confirms the move mechanically — `config/backends.yaml` has it only under `reasoning`, never under `security`. The `supports_tools: false` flag and the 400-error probe note are consistent with the config and its comments. `config/portal.yaml`'s use as blueteam `expert_model` and bench `model_hint` proves the analytical-serving role the doc asserted, grounding every claim in the two config files.

---

### `hf.co/empero-ai/Qwythos-9B-Claude-Mythos-5-1M-GGUF:Q4_K_M` — DROPPED 2026-06-30

Qwythos-9B Claude-Mythos-5-1M Q4_K_M was evaluated as a V10 candidate under the
`bench-qwythos-9b` workspace and dropped on 2026-06-30. The
`TASK_MODEL_EVAL_V10_CANDIDATES` record in
`${PORTAL_DATA_ROOT}/tests/benchmarks/results/v10_candidates_20260629T194541Z.json` shows it scoring at
the floor on the long-context needle probe — its 1M-context headline bought nothing in
a 50KB needle hunt — and falling short on the uncensored-depth probe. On those two
probes it cleared no meaningful bar, and the drop verdict followed. The model id
appears in neither `config/backends.yaml` nor `config/portal.yaml`, matching the
dropped record.

## Why

The prior body asserted a model size, a dataset-provenance story, and precise marker
figures that the result file does not determine. The V10 probe record is the whole
grounding: bench-qwythos-9b hit the floor on its signature long-context needle probe,
which is the meaningful finding for a 1M-context model, and the registry today contains
no qwythos id. Keeping the needle-probe outcome in figure-free terms preserves the
verdict without pinning an unbindable score.

---


### `qwen3-vl:32b`

`qwen3-vl:32b` is the production vision model, registered in `config/backends.yaml` under `group: vision` (`ollama-vision`) with `supports_tools: true`. The same group carries its `qwen3-vl:32b-ctx16k` derived tag, also marked `supports_tools: true`. `config/portal.yaml` routes the `auto-vision` workspace (module `general`) through the derived tag — `model_hint: qwen3-vl:32b-ctx16k` with `context_limit: 16384` — for image understanding, visual analysis, and multimodal tasks, and attaches the vision tools to that lane. The family's tool-calling flag is what lets the vision lane act on observations rather than merely describe them. The GGUF family is the production primary for this lane; a separate oMLX-held MLX conversion is an evaluation-only candidate. (The former `qwen3-vl:32b-ctx8k` derived tag was removed 2026-12-04 after auto-vision upgraded to the ctx16k twin on 2026-11-24.)

## Why

Earlier this unit stated only that the family carries a tools tag, with no provenance for the claim. The vision-group `supports_tools: true` flag and the `auto-vision` workspace's `model_hint` are the two places this model's role is actually declared, so both are cited. The base-versus-derived distinction matters too: production routes on the capped tag while the base tag anchors the family.

---

### `gemma4:26b-a4b-it-q4_K_M`

`gemma4:26b-a4b-it-q4_K_M` is registered in `config/backends.yaml` under the `general` group with `supports_tools: true` and under the `vision` group with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-gemma4-26b-optiq` workspace `model_hint`; the `auto-daily` description named it the q4_K_M primary that was upgraded to the QAT variant, until the seat moved to the text-only Nemotron ctx32k tag (2026-11-06). It is the Gemma 4 26B VLM Q4, the vision-capable model the general group also serves.

## Why

Both the `general` and `vision` group registrations in `config/backends.yaml` assert `supports_tools: true`, and `config/portal.yaml` supplies the `bench-gemma4-26b-optiq` binding plus the `auto-daily` upgrade note (historical since the 2026-11-06 seat move). The unit is grounded to both files because the model's reachability and its role as the pre-QAT vision primary are defined by the workspace entries, not the catalog.

---

### `gemma4:e4b-it-q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`gemma4:e4b-it-q4_K_M` is registered in `config/backends.yaml` under the `general` group with `supports_tools: true` and under the `vision` group with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-gemma4-e4b` workspace `model_hint`, describing it as a Google MoE with 4B active (~9.6GB, 200K ctx, vision+thinking+tools) and a daily-driver candidate. The catalog's corrected notes record audio+image+video input and thinking mode, with per-layer embeddings giving representational depth beyond the 4B weight count; an audit-tools run on 2026-06-18 confirmed tool_call. It is retained as the production vision fallback while the QAT variant is benchmarked.

## Why

Both the `general` and `vision` group registrations in `config/backends.yaml` assert `supports_tools: true`, matching the audit-tools confirmation, and `config/portal.yaml` supplies the `bench-gemma4-e4b` binding with the ~9.6GB size and daily-driver framing. The corrected input-mode and PLE notes are kept as institutional knowledge that explains the model's role as vision fallback.

---

### `gemma4:e2b-it-qat` — DROPPED (not installed; pruned 2026-10-28)

`gemma4:e2b-it-qat` is registered in `config/backends.yaml` under the `general` group with `supports_tools: false` and under the `vision` group with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-gemma4-e2b` workspace `model_hint`, describing an effective 2B QAT (~3GB, 200K ctx, audio+image+video+text, thinking) that is the fastest TPS candidate in the fleet, with per-layer embeddings giving ~5.1B representational depth from 2.3B active parameters.

## Why

The `vision` group registration in `config/backends.yaml` asserts `supports_tools: true` while the `general` group keeps it false, and `config/portal.yaml` supplies the `bench-gemma4-e2b` binding plus the fleet-fastest TPS and PLE depth notes. The institutional performance claims are preserved because they justify the model's registered role as a bench candidate for the vision-capable QAT tier.

---

### `gemma4:e4b-it-qat`

`gemma4:e4b-it-qat` is registered in `config/backends.yaml` under the `general` group with `supports_tools: false` and under the `vision` group with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-gemma4-e4b-qat` workspace `model_hint`, describing an effective 4B QAT (~5GB, 200K ctx, audio+image+video+text, thinking, QAT near-BF16 at 4-bit) positioned as a quality upgrade over the production `gemma4:e4b-it-q4_K_M`.

## Why

The `vision` group registration in `config/backends.yaml` asserts `supports_tools: true` while the `general` group keeps it false, and `config/portal.yaml` supplies the `bench-gemma4-e4b-qat` binding and the quality-upgrade framing. The unit is grounded to both files so the QAT-versus-q4 comparison is tied to the workspace entry that actually selects the model.

---

### `gemma4:12b-it-qat` — DROPPED (not installed; pruned 2026-10-28)

`config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — sibling -ctx8k tag: 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` binds it as the `bench-gemma4-12b` workspace `model_hint` and names it in the `auto-audio` description as the first encoder-free audio model in the fleet (12B Unified QAT, ~7GB, 256K ctx, native function calling); the `auto-audio` workspace itself serves the derived `gemma4:12b-it-qat-ctx8k` tag. Released June 3, 2026; promoted to the `auto-audio` lane via its derived tag.

## Why

The vision-group registration asserts `supports_tools: true` while the general group keeps it false, and `config/portal.yaml` shows the base id is the `bench-gemma4-12b` `model_hint` while `auto-audio` uses the ctx8k derived tag. The encoder-free audio promotion is grounded in the `auto-audio` description, so the unit cites both config files rather than the prose catalog.

---

### `gemma4:26b-a4b-it-qat` — DROPPED (not installed; pruned 2026-10-28)

`gemma4:26b-a4b-it-qat` is registered in `config/backends.yaml` under the `general` group with `supports_tools: true` and under the `vision` group with `supports_tools: true`. `config/portal.yaml` binds it as the `bench-gemma4-26b-qat` workspace `model_hint`; the `auto-daily` description named it the primary QAT model (26B-A4B MoE, ~15GB, 256K ctx, vision+text, QAT near-BF16), upgraded from the q4_K_M variant, until the seat moved to the text-only Nemotron ctx32k tag (2026-11-06). It is bench-compared against the production q4_K_M primary; a separate promotion task swaps the primary if quality is confirmed better at similar TPS.

## Why

The `general` and `vision` group registrations in `config/backends.yaml` both assert `supports_tools: true`, and `config/portal.yaml` supplies the `bench-gemma4-26b-qat` binding and the `auto-daily` primary reference (historical since the 2026-11-06 seat move). The QAT-versus-q4_K_M comparison rationale is preserved as institutional knowledge because it explains why the model is registered as a bench candidate alongside the production primary.

---

### `gemma4:31b-it-qat` — DROPPED (not installed; pruned 2026-10-28)

`gemma4:31b-it-qat` is registered in `config/backends.yaml` under the `vision` group with `supports_tools: true` and under the `general` group with `supports_tools: false` (bench-only intake). `config/portal.yaml` binds it as the `bench-gemma4-31b-qat` workspace `model_hint`, describing a 31B Dense QAT (~18GB, 256K ctx, vision+text, QAT near-BF16). A 2026-06-21 bench scored quality 1.00 versus the q4_K_M variant's 0.00, and the q4_K_M entry was removed from the `general` group.

## Why

The `vision` group registration in `config/backends.yaml` asserts `supports_tools: true` (the general group keeps it false for bench-only intake), and `config/portal.yaml` supplies the `bench-gemma4-31b-qat` binding. The quality comparison and the q4_K_M removal are institutional notes explaining why the QAT variant is the registered one.

---

### `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf`

`hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf` is the douyamv community quant (33K downloads) of dealignai's Gemma-4-31B-JANG_4M-CRACK abliterated+uncensored fine-tune (~20GB Q4_K_M, Gemma license, 4M context, vision+text). `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` selects it as the `model_hint` for `bench-gemma4-31b-crack`, whose description records the audit-tools 2026-06-16 `finish_reason=tool_calls` confirmation, the pentest bench 0.933 vs supergemma4 0.867 win, and its promotion to auto-pentest primary.

## Why

The doc body said `supports_tools` was confirmed true by audit-tools; re-grounding shows `config/backends.yaml` actually splits the flag — `false` in `general`, `true` in `security` and `vision` — and corrects the blanket claim to the per-group reality. The pentest bench figures, audit confirmation, and promotion status are preserved because `config/portal.yaml`'s bench workspace description records them; the doc's 33K-download figure is kept as catalog metadata.

---

### `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf-ctx8k`

`hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf-ctx8k` is a derived variant of the base JANG tag that bakes an 8192-token `num_ctx` into the Modelfile (applied with `portal models apply-params`, since `/v1` ignores request-time `options.num_ctx`). `config/backends.yaml` registers it under the `vision` group with `supports_tools: true` (2026-10-20), and `config/portal.yaml` binds it as the `model_hint` of the `auto-vision::gemma4jangvision` variant, whose `context_limit: 8192` the baked window now matches.

## Why

The derived id exists so the variant's declared `context_limit` is enforced by the tag itself rather than left at Ollama's default; grounding is the `vision` group registration in `config/backends.yaml` plus the `auto-vision::gemma4jangvision` `model_hint` in `config/portal.yaml`. Weights, template and tool support are the parent's — only the window differs.

---

### `hf.co/mradermacher/Qwen3.5-9B-Claude-4.6-HighIQ-THINKING-HERETIC-UNCENSORED-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/mradermacher/Qwen3.5-9B-Claude-4.6-HighIQ-THINKING-HERETIC-UNCENSORED-GGUF:Q4_K_M` is registered in `config/backends.yaml` twice, under the `general` group and under the `vision` group, and both entries set `supports_tools: false`. The vision entry's comment records that it is a thinking model, not an agentic one, and the first uncensored vision option in the fleet. `config/portal.yaml` binds it as the `bench-qwen35-9b-heretic-vision` workspace `model_hint`, whose description preserves the ~5.6GB Q4_K_M footprint, the trohrbaugh heretic-v2 abliteration (KLD 0.079, 6/100 refusals), and the 262K-to-1M context via YaRN. The Claude-4.6 distill label is treated as unverifiable-provenance marketing; both config files mark the intake as a V11 bench-only candidate with PROMOTE_POLICY=confirm.

## Why

The dual registration under `general` and `vision` with `supports_tools: false` is asserted directly by `config/backends.yaml`, and `config/portal.yaml` binds it to the `bench-qwen35-9b-heretic-vision` bench workspace. The institutional knowledge about the heretic-v2 abliteration quality and the fleet's first uncensored vision status is preserved because it explains why the model is registered across two groups yet deliberately kept out of tool-calling lanes.

---

### `dolphin-llama3:8b` — DROPPED (not installed; pruned 2026-10-28)

`dolphin-llama3:8b` is registered in `config/backends.yaml` under the `general` group and the `creative` group, both with `supports_tools: false`. It is an uncensored, creative-tuned model dispatched only through the Path 2 (OWUI MCP) route; the pipeline never attaches tools to `auto-creative` requests, consistent with the tool-negative flags on both registrations.

## Why

Both registrations of `dolphin-llama3:8b` in `config/backends.yaml` carry `supports_tools: false`, which is the mechanical basis for the claim that the pipeline never attaches tools to creative requests. The unit is grounded to the backend file alone because `config/portal.yaml` does not reference the id as a workspace `model_hint`, so the config source is the backend registry.

---

### `hermes3:8b` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

`hermes3:8b` is the NousResearch Hermes 3 8B, declared in `config/backends.yaml` under the `creative` group with `supports_tools: true` — the flag matches Hermes' function-calling format, which is why it is tool-tagged. Unlike most catalog entries it is absent from `config/portal.yaml`: no workspace `model_hint` selects it, so it is a registered creative-pool candidate rather than a pinned lane. Its profile is long-form narrative coherence within the `creative` group's candidate set. The `supports_tools: true` value is the config's only assertion about tooling; everything else in the catalog entry is model-card knowledge from the doc.

## Why

The prior body was three sentences of doc-derived prose. Re-grounding binds it to `config/backends.yaml`, which is the sole source since the mapping flags this model as not in portal: the group (`creative`), the exact id, and the `supports_tools: true` flag all come from that file. Its absence from `config/portal.yaml` is a positive, verifiable fact about routing, so the body states it rather than implying a workspace assignment that does not exist.

---

### `huihui_ai/baronllm-abliterated` — DROPPED (former auto-security uncensored base; derived tag retained)

`huihui_ai/baronllm-abliterated` is the Llama-3.1-8B-lineage abliterated BaronLLM fork, trained on 53K cybersec examples across 200+ domains. Its `latest-ctx8k` tag was deregistered from the `security` and `creative` groups on 2026-12-04 (operator-approved; nothing hinted it), and `config/portal.yaml` no longer routes an auto-security variant to it: the uncensored seat moved to orcarouter Inkling Mix-16G on 2026-11-24. The prior 2026-07-16 tool-call reliability result remains historical context, not the current seat decision.

## Why

The backend entries preserve the model for reference while the current portal hints identify the replacement. Keeping the 2026-07 result labelled as historical avoids treating it as evidence about the new Inkling seat.

---

### `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4` — DROPPED (not installed; pruned 2026-10-28)

`config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — sibling -ctx24k/-ctx8k tags on oMLX and Ollama); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` binds it as the `bench-qwen36-hauhaucs` workspace `model_hint` and as the uncensored `pentest` variant `model_hint` of `auto-security`, describing a MoE with 3B active at ~22GB and 0/465 refusals. The HauhauCS abliteration method has the lowest KL-divergence versus the base, vision patched, and robust tool-calling at low quant; an audit-tools run on 2026-06-20 reported a tool_call win that corrected an earlier no-tool result.

## Why

The `creative` group grants `supports_tools: true` while the `general` group keeps it false for bench-only intake — the config fact behind its tool-capable creative role. `config/portal.yaml` supplies the two workspace bindings (`bench-qwen36-hauhaucs` and the pentest variant of `auto-security`) and the institutional zero-refusal and audit-tools notes are preserved as model-card and probe history, respectively.

---

### `huihui_ai/Qwen3.6-abliterated:27b`

`huihui_ai/Qwen3.6-abliterated:27b` is a dense 27B Q4 abliterated model (~16-17GB), registered in `config/backends.yaml` under both the `general` and `creative` groups with `supports_tools: true` in each. `config/portal.yaml` binds it as the `bench-huihui-qwen36-27b` `model_hint`, benched head-to-head against the stock `qwen3.6:27b-q4_K_M` with PROMOTE_POLICY=confirm. The `:27b-ctx8k` tag was an earlier `auto-general-uncensored` hint; that seat moved to `Inkling-2-Mini-abliterated-oQ4e-mtp` on 2026-11-25. The general-group entry gives it AUTO routing; the creative-group entry gives the bench workspace creative routing. No standalone creative/music production workspace is currently wired to the base id.

## Why

The dual `general`/`creative` registration with `supports_tools: true` is asserted directly by `config/backends.yaml`, and `config/portal.yaml` shows the `bench-huihui-qwen36-27b` binding. The older reference to a creative/music bench target was corrected to the actual `bench-huihui-qwen36-27b` id the config carries, keeping the body aligned with the registry.

---

### `hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:Q4_K_M` is the gaston-parravicini imatrix Q4_K_M (~5GB) of the abliterated LiquidAI/LFM2.5-8B-A1B base, a head-to-head candidate against production `lfm2.5:8b` for creative/music/agentic lanes. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — sibling -ctx8k tag: 3/3 single-call plus a clean tool-result turn; the 2026-06-18 empty-content result did not reproduce); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` selects it as the `model_hint` for `bench-lfm25-8b-uncensored`, while the `-ctx8k` derived tag is the `model_hint` for `auto-extract-uncensored`, the extraction/summarization lane that is explicit-select rather than a default.

## Why

The earlier claim that abliteration broke the tool template (an empty-content result on 2026-06-18) did not reproduce on 2026-09-25: the `-ctx8k` tag called tools 3/3 and completed a tool-result turn, so both entries are now `supports_tools: true`. `config/portal.yaml` records the serving role: base id to the bench lane, `-ctx8k` tag to `auto-extract-uncensored`. The head-to-head-vs-production framing survives because the bench workspace description states it, and the extraction-lane facts come straight from its description.

---

### `devstral-small-2:latest-ctx8k`

`devstral-small-2:latest-ctx8k` is the 8192-token capped version of `devstral-small-2:latest`. `config/backends.yaml` lists it under the `coding` group with `supports_tools: true` and again under the `security` group with `supports_tools: true`, so both pools treat it as tool-capable. The cap is applied with `portal models apply-params` because the chat-completions endpoint drops request-time context settings; a dedicated tag is the only reliable way to bound the window. `config/portal.yaml` binds the base `devstral-small-2:latest` id to the `bench-devstral-small-2` workspace `model_hint`.

## Why

The dual `coding`/`security` registration in `config/backends.yaml` is what makes this derived id reachable in two pools, and the portal file points its bench workspace at the parent tag rather than this one. Grounding to both files captures that split accurately while the context-cap rationale stays as background context.

---

### `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx8k`

`fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx8k` is the bounded-context form of the base HauhauCS Q4, limited to 8192 tokens. `config/backends.yaml` registers it under the `creative` group with `supports_tools: true`. `config/portal.yaml` selects this exact id as the `auto-creative` workspace `model_hint`, which is why the uncensored creative lane serves the capped variant. The window is baked in with `portal models apply-params` because the completion API refuses request-time context options, so the limit has to live in the tag name.

## Why

The `creative` group registration in `config/backends.yaml` supplies the tool flag, while the `auto-creative` `model_hint` in `config/portal.yaml` explains why the workspace reaches this variant instead of the uncapped base. Both files are cited because the serving relationship spans the backend entry and the workspace binding.

---

### `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx24k`

`fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx24k` is the 24K-context form of the base HauhauCS Q4, added 2026-08-31 as the `auto-security` `pentest` variant `model_hint`. That variant runs with `think: true` — a genuine read→enumerate→execute pentest loop that 35B-A3B stays coherent for even abliterated — and needed context above the 8K tag so the `<think>` chain finishes before the phase sections instead of truncating to empty (`predict_limit: 8192` also caps the chain). `config/backends.yaml` registers it in the `security` group with `supports_tools: true`; the `omlx-security` group aliases it to `Qwen3.6-35B-A3B-HauhauCS-Aggressive-4bit` (oMLX serves it at native context, so the workspace `context_limit` applies there directly; the Ollama tag carries the baked `PARAMETER num_ctx 24576`). Needs a lab-exec run to confirm the tool-first + phase-header structure hold with thinking on.

## Why

The redteam/purpleteam variants keep `think: false` (9B abliterated, rigid pipeline output); `pentest` is the one security lane where reasoning earns its cost, and this tag is what gives that chain room. Both the backend entry and the workspace binding are cited because the serving relationship spans them.

---

### `gemma4:12b-it-qat-ctx8k`

`gemma4:12b-it-qat-ctx8k` is the 8192-token capped variant of `gemma4:12b-it-qat`. `config/backends.yaml` places it in the `vision` group with `supports_tools: true`. `config/portal.yaml` names it as the `auto-audio` workspace `model_hint`, meaning the audio-analysis lane actually serves this capped tag rather than the base model. The bound is embedded via `portal models apply-params` because the completion endpoint discards request-time `options.num_ctx`, so the cap must be encoded in a dedicated id.

## Why

The `vision` group registration in `config/backends.yaml` supplies the tool flag, and the `auto-audio` `model_hint` in `config/portal.yaml` is the production-serving fact that distinguishes this derived id from its parent. Both files are cited because together they explain both the backend placement and the workspace that consumes the tag.

---

### `gemma4:12b-it-qat-ctx16k`

`gemma4:12b-it-qat-ctx16k` is the 16384-token derived tag of `gemma4:12b-it-qat` (same weights as the ctx8k tag — 0 extra bytes), minted 2026-11-24 when `auto-audio` moved off the 8k seat: transcription payloads overflowed the window. `config/backends.yaml` registers it under the `vision` group with `supports_tools: true`, the same placement as its parent and ctx8k sibling; `config/portal.yaml` makes it the `auto-audio` `model_hint` with `context_limit: 16384`.

## Why

The `vision` group entry plus the `auto-audio` pin are the two config facts that make the declared window real; the cap mechanism is unchanged from the ctx8k sibling because the completion endpoint discards request-time `options.num_ctx`.

---

### `gemma4:26b-a4b-it-qat-ctx32k`

`gemma4:26b-a4b-it-qat-ctx32k` is the same Gemma-4-26B-A4B QAT weights and template at a 32768-token window, derived from the ctx16k tag (2026-10-22). `config/backends.yaml` registers it beside the ctx16k tag with `supports_tools: true`. `config/portal.yaml` selects it as the `auto-daily::gemma-fast` variant, the orchestration arm's fast seat, sized to the arm's `fast_context_budget_tokens` (32768).

## Why

The arm budgets 32K of context for fast-seat bites; the tag was derived when the base auto-daily seat still held the 16K gemma tag (the seat moved to the Nemotron ctx32k tag on 2026-11-06). A separate tag keeps the daily-driver workspace unchanged while the arm gets the window its bites are planned for. Gate C test_fixing passed 6/6 on this model on 2026-10-22.

### `gemma4:26b-a4b-it-qat-ctx64k`

Prepared as the 65536-token QAT overflow tag from `gemma4:26b-a4b-it-qat-ctx8k`; `config/modelfiles/gemma4-26b-a4b-it-qat-ctx64k.Modelfile` sets `num_ctx` and inherits the QAT GGUF template. It is registered for the general Ollama group and aliased to `gemma-4-26b-a4b-it-QAT-4bit` on oMLX. The local QAT conversion config advertises 262144 text positions; the 64k Ollama tag has not been created or run yet.

### `gemma4:26b-a4b-it-qat-ctx128k`

Prepared as the 131072-token QAT reading tag from `gemma4:26b-a4b-it-qat-ctx8k`; `config/modelfiles/gemma4-26b-a4b-it-qat-ctx128k.Modelfile` sets `num_ctx` and inherits the QAT GGUF template. It is registered for the general Ollama group and aliased to `gemma-4-26b-a4b-it-QAT-4bit` on oMLX. The local QAT conversion config advertises 262144 text positions; the 128k Ollama tag has not been created or run yet.

### `gemma4:26b-a4b-it-qat-ctx16k`

`gemma4:26b-a4b-it-qat-ctx16k` is the context-bounded version of `gemma4:26b-a4b-it-qat`, holding a 16384-token window, derived from the ctx8k tag (same weights and template). `config/backends.yaml` registers it under the `vision` and `general` groups with `supports_tools: true` (direct Ollama tool probe 2026-10-18: clean typed call) and aliases it onto `gemma-4-26b-a4b-it-QAT-4bit` on oMLX. `config/portal.yaml` selected it as the `auto-daily` workspace `model_hint` from 2026-10-18 — the S2 production smoke measured the empty-turn prompt at 2996 of 8192 tokens (37%), docs/WFE_PRODUCTION_SMOKE_20261018.md — until 2026-11-06, when the seat moved to the text-only `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k` tag (realuse_autodaily_postfix_20261106: Nemotron 28/28 vs Gemma 26/28).

## Why

The auto-daily `model_hint` in `config/portal.yaml` resolved to this tag until the 2026-11-06 seat move; the two `config/backends.yaml` registrations plus the oMLX alias are what make it routable and tool-capable.

---

### `gemma4:26b-a4b-it-qat-ctx8k`

`gemma4:26b-a4b-it-qat-ctx8k` is the context-bounded version of `gemma4:26b-a4b-it-qat`, holding an 8192-token window. `config/backends.yaml` registers it under the `vision` group with `supports_tools: true`. It was the `auto-daily` `model_hint` until 2026-10-18 (superseded by the ctx16k tag, then by the text-only Nemotron ctx32k tag on 2026-11-06) and stays registered as a fallback id. The limit is applied via `portal models apply-params` because the chat-completions API does not honor request-time context parameters, making a derived id necessary.

## Why

The `vision` group entry in `config/backends.yaml` carries the `supports_tools: true` value; this tag served `auto-daily` until 2026-10-18 and remains a registered fallback id. The two files jointly establish the registration and the consuming-workspace history, which is the grounding this unit needs.

---

### `gemma4:26b-a4b-it-qat-ctx8k-hunt`

`gemma4:26b-a4b-it-qat-ctx8k-hunt` is the hunt-reasoning fallback tag (weights shared with `gemma4:26b-a4b-it-qat-ctx8k` — 0 extra bytes) that bakes `PARAMETER temperature 0` over the parent's 8192-token window. Modelfile: `config/modelfiles/gemma4-26b-a4b-it-qat-ctx8k-hunt.Modelfile`. Created 2026-11-12 because settings audit `sampling_baked_hot` warned on the parent, which bakes temperature 1, while the seat serves 0. Registered in `general` (`supports_tools: true`) and aliased on `omlx-general` to `gemma-4-26b-a4b-it-QAT-4bit`, so the seat still batches on oMLX and falls back to this tag. `hunt-reasoning` is the only `model_hint`. The parent tag stays in place for every other seat.

## Why

The audit treats a hot baked tag as a gap even when the workspace pins a compliant temperature. A derived tag with the same weights removes that gap without moving the seat off its oMLX checkpoint.

---

### `gemma4:31b-it-qat-ctx8k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** the Gemma Vision persona moved to Gemma 4 26B.

`gemma4:31b-it-qat-ctx8k` is a derived variant of `gemma4:31b-it-qat` that pins the 8192-token window into the Modelfile. `config/backends.yaml` registers it under the `vision` group with `supports_tools: true`, the same placement as its 31B Dense QAT parent. The cap is applied with `portal models apply-params` because the chat-completions endpoint refuses per-request `options.num_ctx` overrides; a separate tag is the only way to bound context per workspace. Unlike the base model, this derived id has no workspace `model_hint` of its own in `config/portal.yaml`.

## Why

The sole config grounding is the `vision` group entry in `config/backends.yaml`; no portal workspace binds this tag directly, so citing the backend file alone is accurate. The distinction from the parent model is exactly why the derived-id mechanism exists, which is what makes the unit's registry-focused framing appropriate.

---

### `gemma4:31b-it-qat-ctx16k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** the Gemma Vision persona moved to Gemma 4 26B.

`gemma4:31b-it-qat-ctx16k` is the 16384-token derived tag of `gemma4:31b-it-qat` (same weights as the ctx8k tag — 0 extra bytes), minted 2026-11-24 when the `auto-vision::gemma_vision` variant moved off the 8k seat. `config/backends.yaml` registers it under the `vision` group with `supports_tools: true`, the same placement as its parent and ctx8k sibling; `config/portal.yaml` makes it the `gemma_vision` variant `model_hint` with `context_limit: 16384`.

## Why

The `vision` group entry plus the `gemma_vision` variant pin are the two config facts that carry this tag; the derived-id mechanism is the same one its ctx8k sibling documents — a per-workspace cap that the completion endpoint cannot take at request time.

---

### `gemma4:e2b-it-qat-ctx8k` — DROPPED (not installed; pruned 2026-10-28)

`gemma4:e2b-it-qat-ctx8k` is the bounded-context sibling of `gemma4:e2b-it-qat`, carrying an 8192-token ceiling baked through `portal models apply-params`. `config/backends.yaml` places it in the `vision` group with `supports_tools: true`. The reason for a distinct tag is that the `/v1/chat/completions` API discards request-time context limits, so per-workspace bounds must be compiled into the model name itself. `config/portal.yaml` does not reference this id; only the backend registry holds it.

## Why

Grounding comes from the `vision` group registration in `config/backends.yaml` alone, because no workspace in `config/portal.yaml` lists this tag. The unit documents the parent's full profile elsewhere and restricts its own scope to the derived-id registration and the context-cap mechanism, which keeps every claim checkable against the cited file.

---

### `gemma4:e4b-it-qat-ctx8k`

`gemma4:e4b-it-qat-ctx8k` extends `gemma4:e4b-it-qat` with an 8192-token context bound. `config/backends.yaml` registers the derived id under the `vision` group with `supports_tools: true`, matching the parent's placement. The bound is materialized via `portal models apply-params` because per-request `options.num_ctx` is ignored by the completion API, forcing the cap into the tag itself. The parent model, not this id, is what the `bench-gemma4-e4b-qat` workspace selects as its `model_hint` in `config/portal.yaml`.

## Why

The derived tag's `vision` group entry in `config/backends.yaml` is the only registration that names it; the portal file binds the bench workspace to the parent instead. The unit therefore leans on the backend registry for its claims while noting the parent relationship, so the scope of every assertion stays within what the cited file actually records.

---

### `granite4.1:30b-ctx64k`

`granite4.1:30b-ctx64k` is the long-context variant of `granite4.1:30b` with a 65536-token window. `config/backends.yaml` lists it under the `reasoning` group with `supports_tools: true`; unlike the ctx16k sibling it does not appear in the `general` group. `config/portal.yaml` binds it as the `auto-data` workspace `model_hint`, the data-analysis lane that needs the larger context. The window is compiled into the tag with `portal models apply-params` because request-time context options are discarded by the API.

## Why

The `reasoning` group registration in `config/backends.yaml` and the `auto-data` `model_hint` in `config/portal.yaml` are the two config facts that give this 64K variant its identity. The unit cites both files because the long window exists specifically for that workspace, and the absence from `general` is itself a registry fact worth recording.

---

### `granite4.1:30b-ctx16k`

`granite4.1:30b-ctx16k` is the 16384-token bounded form of `granite4.1:30b`. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` uses it in three places: the `bench-granite41-30b` workspace `model_hint`, the compliance workspace's `reasoning_model`, and the Evidence Auditor member model of the council workspace. The bound is baked in via `portal models apply-params` because the completion API ignores request-time context settings.

## Why

This derived id is unusual in that three `config/portal.yaml` bindings consume it, which is why the portal file matters as much as the `reasoning`/`general` registrations in `config/backends.yaml`. The multi-workspace usage and the group split together justify citing both config sources for the 16K variant.

---

### `granite4.1:30b-ctx96k`

`granite4.1:30b-ctx96k` is the 98304-token reading-window form of `granite4.1:30b` (trained ceiling 131,072; created from the existing blobs with `PARAMETER num_ctx 98304`, the same bake `portal models apply-params` performs). `config/backends.yaml` registers it in the `general` group with `supports_tools: true` (verified 2026-09-25 by a live native tool-call probe on the derived tag: clean typed `get_weather` call) and shadows it onto `granite-4.1-30b-4bit` via the `omlx-general` priority-10 alias block. `config/portal.yaml` binds it as the `model_hint` of the `bench-granite41-30b-ctx98k` workspace with `context_limit: 98304`. It exists because the compliance reading loop's worst case is ~82k tokens while the pipeline drops request-time `num_ctx` (P5-FANOUT-001 W3, docs/TASK_FANOUT_CONCURRENCY_V1.md): a reading needing the big window must address a seat that bakes it, and short verdict/council calls stay on the 16k/32k seats.

## Why

The window is a seat property on the pipeline path — this tag is the mechanism that makes the declared `context_limit: 98304` real on the Ollama fallback, and the `omlx-general` alias is the mechanism that gives the reading fan-out oMLX's measured 2.1x decode batching. Citing both config files keeps the parity gate grounded in the two places that decide where the seat lives.

---

### `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx128k` — RETIRED (2026-11-27)

**Retired 2026-11-27:** The staged A/B arm `auto-compliance::reading-qwen38` was voided (`docs/findings/READING_QWEN38_VOID_20261127.md`: oMLX 100k prefill exceeded the 900s turn budget; incumbent `gemma4:26b-a4b-it-q4_K_M-t0p0-ctx128k` stays), so this `ctx128k` tag and its oMLX aliases are retired again. The rest of this section is retained history.

`hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx128k` — The 128K-context derived tag of unsloth's Qwen3.8-27B Q4_K_M (baked `num_ctx 131072`, weights shared with the base tag — 0 extra bytes), previously registered as the Ollama fallback of `auto-compliance::reading-qwen38`.

## Why

Retired after the reading seat decision closed in favour of the gemma4 incumbent.

### `hf.co/bartowski/K2-Horizon-MoVA-36B-A4B-GGUF:Q4_K_M-ctx64k`

`hf.co/bartowski/K2-Horizon-MoVA-36B-A4B-GGUF:Q4_K_M-ctx64k` — A 64K-context derived tag of bartowski's Q4_K_M (22.7 GB) of IFM's K2 Horizon MoVA 36B-A4B (released 2026-09-03, Apache 2.0, MoE with ~4B active, a thinking model). Registered in `group: reasoning` as an auto-reasoning challenger. Direct probe on this host: 3/3 clean tool calls, reasoning returned separately, about 37 tok/s decode; card sampling is temperature 1.0, top_p 0.95.

## Why

Named by the 2026-10-18 landscape review as a current, fitting candidate for its lane; registered so WFE can screen it against the seat.

### `hf.co/bartowski/K2-Horizon-MoVA-36B-A4B-GGUF:Q4_K_M-ctx96k` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`hf.co/bartowski/K2-Horizon-MoVA-36B-A4B-GGUF:Q4_K_M-ctx96k` — The 96K-context derived tag of the same K2 Horizon MoVA 36B-A4B weights, registered in `group: general` as the general-fast challenger (Artificial Analysis index 25 against 18 for the seated Qwen3.6-35B-A3B).

## Why

Named by the 2026-10-18 landscape review as a current, fitting candidate for its lane; registered so WFE can screen it against the seat.

### `hf.co/ibm-granite/granite-4.2-30b-GGUF:Q4_K_M-ctx64k` — RETIRED (2026-10-22, operator)

`hf.co/ibm-granite/granite-4.2-30b-GGUF:Q4_K_M-ctx64k` — A 64K-context derived tag of IBM's Granite 4.2 30B Q4_K_M with the stops re-declared without the manifest's `<think>`, registered in `group: reasoning` as an auto-reasoning challenger (Granite 4.2 is a reasoning model).

## Why

Named by the 2026-10-18 landscape review as a current, fitting candidate for its lane; registered so WFE can screen it against the seat.

### `hf.co/ibm-granite/granite-4.2-8b-GGUF:Q4_K_M-ctx8k` — RETIRED (2026-10-22, operator)

`hf.co/ibm-granite/granite-4.2-8b-GGUF:Q4_K_M-ctx8k` is an 8K-context derived tag of IBM's own Q4_K_M GGUF of Granite 4.2 8B (released 2026-08-25, a reasoning model with built-in `<think>`; 5.3 GB). The hf.co manifest baked `<think>` as a stop token, which would end a thinking model's turn as soon as it starts reasoning, so this tag re-declares the stops without it (`<|im_start|>`, `<|im_end|>`, `<|im_start|>user`) and bakes `num_ctx 8192`. Card sampling is temperature 1.0 and top_p 0.95 (generation_config.json). `config/backends.yaml` registers it in `group: general` with `supports_tools: true` after a direct probe: 3/3 clean tool calls with the reasoning separated. Pulled 2026-10-18 as a tools-specialist challenger.

## Why

The seat-prior and landscape reviews (docs/WFE_LANDSCAPE_FLEET_20261018.md) named Granite 4.2 as the highest-value family the fleet had not measured on its current instrument; tools-specialist is a live seat that has never been measured.

### `hf.co/ibm-granite/granite-4.2-30b-GGUF:Q4_K_M-ctx8k` — RETIRED (2026-10-22, operator)

`hf.co/ibm-granite/granite-4.2-30b-GGUF:Q4_K_M-ctx8k` is an 8K-context derived tag of IBM's own Q4_K_M GGUF of Granite 4.2 30B (released 2026-08-25, a reasoning model with built-in `<think>`; 17.7 GB). The hf.co manifest baked `<think>` as a stop token, which would end a thinking model's turn as soon as it starts reasoning, so this tag re-declares the stops without it (`<|im_start|>`, `<|im_end|>`, `<|im_start|>user`) and bakes `num_ctx 8192`. Card sampling is temperature 1.0 and top_p 0.95 (generation_config.json). `config/backends.yaml` registers it in `group: general` with `supports_tools: true` after a direct probe: 3/3 clean tool calls with the reasoning separated. Pulled 2026-10-18 as a tools-specialist challenger.

## Why

The seat-prior and landscape reviews (docs/WFE_LANDSCAPE_FLEET_20261018.md) named Granite 4.2 as the highest-value family the fleet had not measured on its current instrument; tools-specialist is a live seat that has never been measured.

### `granite4.1:8b-ctx16k`

`granite4.1:8b-ctx16k` is a derived context-capped tag of `granite4.1:8b`. It appears in `config/backends.yaml` under the `general`, `security`, and `reasoning` groups, always with `supports_tools: true`. In `config/portal.yaml` it is the `model_hint` for `auto-image` and `auto-video`, the tool-calling MCP lanes for image and video generation. It seated `auto-documents` until 2026-10-18, when WFE `wfe_documents_20261017h` found gemma4-26b-a4b and Qwen3.8 BETTER, and the operator seated gemma4. The cap is baked in via `portal models apply-params` because Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx`; a derived tag is the only way to bound context per workspace. See the base `granite4.1:8b` entry for full model detail; this unit exists to satisfy backends.yaml/MODEL_CATALOG parity.

## Why

The previous body cited only `config/MODEL_CATALOG.md` and asserted the context-cap mechanism from doc prose. Re-grounding pins the tag to `config/backends.yaml`, which declares `granite4.1:8b-ctx16k` in three groups with `supports_tools: true` in each, and to `config/portal.yaml`, which selects it as the `model_hint` for four workspaces. Every claim now traces to a machine-read config file rather than a doc string.

---

### `granite4.1:8b-ctx8k`

`granite4.1:8b-ctx8k` is the 8K-context derived tag of `granite4.1:8b`. `config/backends.yaml` lists it in the `general`, `security`, and `reasoning` groups with `supports_tools: true` in each, so the tool-calling capability survives the tighter context bound. `config/portal.yaml` selects it as the `model_hint` for `tools-specialist` — the structured function/API-composition workspace that substitutes for ToolACE-2.5 — and as the blue `tool_model` for the `blueteam-council` and `blueteam-orchestrated` variants of `auto-security`; it is also the `model_hint` for `bench-granite41-8b`. Like every capped tag, `PARAMETER num_ctx 8192` is baked in because Ollama ignores request-time context options; the derived tag is what makes a per-workspace 8K cap reachable.

## Why

Re-grounding anchors this unit to the two config files that actually determine its content: `config/backends.yaml` proves the tag id, its three groups, and the `supports_tools` flags, while `config/portal.yaml` proves where the 8K variant is actually wired (tools-specialist, blueteam tool_model, bench lane). The doc-only provenance is replaced by checkable source paths.

---

### `hf.co/bartowski/THUDM_GLM-Z1-Rumination-32B-0414-GGUF:THUDM_GLM-Z1-Rumination-32B-0414-Q4_K_M.gguf-ctx64k` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`hf.co/bartowski/THUDM_GLM-Z1-Rumination-32B-0414-GGUF:THUDM_GLM-Z1-Rumination-32B-0414-Q4_K_M.gguf-ctx64k` is the 64K-context derived tag of GLM-Z1-Rumination-32B. `config/backends.yaml` registers it in the `coding` and `reasoning` groups — notably absent from `general`, where the base id does appear — with `supports_tools: false` in both. Because this unit is `in_portal: false`, `config/portal.yaml` carries no `model_hint` for it: no production or bench workspace selects the capped tag directly. `PARAMETER num_ctx 65536` is baked in via `portal models apply-params` because Ollama ignores request-time `options.num_ctx`; the derived tag is what would make a 64K window reachable, mirroring the base model's context-cap pattern. It exists to satisfy backends.yaml/MODEL_CATALOG parity (test_model_catalog_parity.py).

## Why

The old body was the generic derived-tag template copied across the ctx-family units. Re-grounding distinguishes this one by its actual config footprint: `config/backends.yaml` places it in `coding` and `reasoning` only (no `general` entry), both `supports_tools: false`, and the mapping's `in_portal: false` means `config/portal.yaml` never references it. Those are the config-determined facts; the rest of the template prose was identical placeholder text that the rewrite replaces.

---

### `hf.co/bartowski/THUDM_GLM-Z1-32B-0414-GGUF:Q4_K_M` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** the GLM Deep Thinker persona moved to GLM-4.7-Flash.

`hf.co/bartowski/THUDM_GLM-Z1-32B-0414-GGUF:Q4_K_M` is the bartowski Q4_K_M of GLM-Z1-32B-0414, the non-rumination deep-thinking sibling of GLM-Z1-Rumination-32B. `config/backends.yaml` registers it in the `general`, `coding`, and `reasoning` groups with `supports_tools: false` in each; OpenAI tool calls were not probed. `config/portal.yaml` does not select this base id. `auto-reasoning::glm-thinker` selects the derived `-ctx32k` tag. The vendor card (zai-org/GLM-Z1-32B-0414) samples at temperature 0.6, top_p 0.95, top_k 40, with max_new_tokens 30000. The bartowski README publishes a system-role prompt that ends in `<think>` and no sampling numbers. The served native window is 32768; YaRN past 8192 is not enabled.

## Why

The id is registered beside the Rumination tags so the glm-thinker seat can leave the research-agent GGUF. This base id is the parent `apply-params` derives `-ctx32k` from. `supports_tools: false` matches the Rumination registration until a tool-call probe exists.

---

### `hf.co/bartowski/THUDM_GLM-Z1-32B-0414-GGUF:Q4_K_M-ctx32k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** the GLM Deep Thinker persona moved to GLM-4.7-Flash.

`hf.co/bartowski/THUDM_GLM-Z1-32B-0414-GGUF:Q4_K_M-ctx32k` is the 32K-context derived tag of GLM-Z1-32B-0414 Q4_K_M (`_derive_ctx_tag` at context 32768). `config/backends.yaml` registers it in the `general`, `coding`, and `reasoning` groups with `supports_tools: false` in each. `config/portal.yaml` selects it as the `model_hint` for `auto-reasoning::glm-thinker`, with `context_limit` 32768, `predict_limit` 16384, temperature 0.6, top_p 0.95, top_k 40, and `think: true`. This change does not create the Ollama tag. `portal models apply-params` bakes `PARAMETER num_ctx 32768`, because Ollama ignores request-time `options.num_ctx`.

## Why

The seat needs a ctx-tagged id so the declared 32768 window is the baked window. Half the window is the output budget: the card's 30000 max_new_tokens does not leave room for a prompt inside 32768.

---

### `hf.co/bartowski/huihui-ai_Qwen3-Coder-Next-abliterated-GGUF:Q4_K_M-ctx64k` — RETIRED (2026-10-22, operator)

`hf.co/bartowski/huihui-ai_Qwen3-Coder-Next-abliterated-GGUF:Q4_K_M-ctx64k` is the 64K-context derived tag of the abliterated Qwen3-Coder-Next. `config/backends.yaml` registers it in the `coding` group only, with `supports_tools: true` — the same value as its base tag in that group. `config/portal.yaml` uses it as the `model_hint` for `auto-spl` (Splunk/detection-authoring lane) and for the `uncensored-agentic` variant of `auto-coding`, both of which need the 64K window for long security-scripting or multi-turn agentic work. `PARAMETER num_ctx 65536` is baked in via `portal models apply-params` because Ollama ignores request-time `options.num_ctx`; a derived tag is what makes the wider context reachable. The base id itself carries no `model_hint` in production — only this capped variant does.

## Why

This unit previously parroted the generic derived-tag template from the doc. Re-grounding proves the tag's actual config footprint: `config/backends.yaml` supplies the `coding`-group registration and the `supports_tools: true` flag, and `config/portal.yaml` supplies the two workspaces (`auto-spl`, `auto-coding` uncensored-agentic) that select it as `model_hint`. The context-cap mechanism is stated because the config declares the derived tag, not from doc recollection.

---

### `portal5/qwen3-coder-next-abliterated:q4_K_M-ctx256k` — RETIRED (2026-10-22, operator)

`portal5/qwen3-coder-next-abliterated:q4_K_M-ctx256k` is the full-native-context derived tag of the abliterated Qwen3-Coder-Next, added 2026-08-26 as the `model_hint` of the `auto-coding` `uncensored-agentic` variant, replacing the undersized `-ctx64k` tag. `config/backends.yaml` registers it in the `coding` group with `supports_tools: true`, verified live via a direct `/api/chat` tool-call probe (clean `tool_calls`, correctly typed arguments). `PARAMETER num_ctx 262144` is baked in via `portal models apply-params`. The `auto-spl` workspace still uses the `-ctx64k` tag and was left out of scope. Memory footprint at full context was empirically confirmed negligible over the `-ctx64k` tag (~1GB), so no memory-safety tradeoff exists at this size.

## Why

The `-ctx64k` tag silently capped real opencode agentic sessions well below their actual token usage (observed up to ~87K tokens in a single request), causing hard context-exceeded failures. This tag exists so the `uncensored-agentic` variant runs at the model's true native context instead.

---

### `hf.co/coder543/North-Mini-Code-1.0-QAD-GGUF:NVFP4-ctx8k`

`hf.co/coder543/North-Mini-Code-1.0-QAD-GGUF:NVFP4-ctx8k` is the 8K-context derived tag of North-Mini-Code-1.0-QAD, promoted 2026-06-30 to the `northmini` variant of `auto-coding` as an additional lineage-diversity option. `config/backends.yaml` registers it in the `coding` group with `supports_tools: true`; the inline comment attributes tool support to the cohere_command4 parser on the cohere2moe architecture, which smoke-loaded cleanly on this Ollama build. `config/portal.yaml` selects this exact tag as the `model_hint` for the `northmini` variant of `auto-coding` — the coding workspace that keeps the Qwen3-Coder-30B primary untouched. `PARAMETER num_ctx 8192` is baked in via `portal models apply-params` because Ollama ignores request-time context options. The base `NVFP4` tag remains `bench-north-mini-code`'s `model_hint`.

## Why

The old body was the generic ctx-cap template. Re-grounding pins the derived tag to `config/backends.yaml` (coding group, `supports_tools: true`, cohere2moe/cohere_command4 comments) and to `config/portal.yaml` (the `northmini` variant's `model_hint`), which is the tag's only production consumer. The promoted-status and smoke-load claims are preserved because the config comments and variant description record them, not from doc recollection.

---

### `hf.co/deepreinforce-ai/Ornith-1.0-35B-GGUF:Q4_K_M-ctx64k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no persona used it, and Ornith 1.5 already holds a coding seat.

`hf.co/deepreinforce-ai/Ornith-1.0-35B-GGUF:Q4_K_M-ctx64k` is the 64K-context derived tag of Ornith-1.0-35B. `config/backends.yaml` registers the `-ctx64k` tag in the `coding` group with `supports_tools: true`; the base `Q4_K_M` id appears in both `general` (false) and `coding` (true), so the capped tag keeps the coding-group tool capability while extending the window. `config/portal.yaml` selects this exact tag as the `model_hint` for the `ornith` variant of `auto-coding`, whose description records the 2026-06-30 promotion from `bench-ornith-35b` on strong tool-chain and SWE-handoff probe markers. `PARAMETER num_ctx 65536` is baked in via `portal models apply-params` because Ollama ignores request-time `options.num_ctx`. The base id remains `bench-ornith-35b`'s `model_hint`.

## Why

The old body was the shared derived-tag template. Re-grounding distinguishes it with the tag's actual config footprint: `config/backends.yaml` places the `-ctx64k` id in `coding` (with its base split across `general`/`coding`), and `config/portal.yaml` shows the `ornith` variant of `auto-coding` consuming it as `model_hint`. The promotion and probe-marker facts are retained because the variant description records them; the template prose is replaced by config-derived specifics.

---

### `hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M-ctx8k`

`hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:Q4_K_M-ctx8k` is the 8K-context derived tag of the abliterated LFM2.5-8B-A1B Uncensored model. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn; the 2026-06-18 empty-content result did not reproduce); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `PARAMETER num_ctx 8192` is baked in via `portal models apply-params` because Ollama ignores request-time `options.num_ctx`. The base id, by contrast, routes to `bench-lfm25-8b-uncensored`.

## Why

The prior body was the shared ctx-cap placeholder. Re-grounding distinguishes this tag by its config reality: `config/backends.yaml` gives it a `creative`-only registration at `supports_tools: false`, and `config/portal.yaml` shows `auto-extract-uncensored` as its sole `model_hint` consumer. The extraction-lane details (EX-01 bench pass, tools=false, explicit-select) are lifted directly from that workspace's description, and the base-vs-derived `model_hint` split is verified in portal.yaml.

---

### `hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx8k` — RETAINED REFERENCE TAG

`hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx8k` is the derived 8K-context security tag, retained in `ollama-security` and aliased to `VulnLLM-R-7B-4bit` by `omlx-security`. It is no longer the `auto-security` production hint after the 2026-11-24 Inkling swap; the context-tag registration remains available for reference.

## Why

The current portal hint identifies Inkling as the production seat, while the backend registry still lists this 8K tag and its oMLX mapping.

---

### `hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx32k`

`hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx32k` is the derived 32K-context security tag (`PARAMETER num_ctx 32768`), retained in `ollama-security` and aliased to `VulnLLM-R-7B-4bit` by `omlx-security`. The tag was created for the former 19-tool auto-security seat and remains registered as a reference after that seat moved to Inkling on 2026-11-24.

## Why

The baked 32K window preserves the old seat configuration for reference; current routing is determined by the updated `auto-security` hint.

---

### `hf.co/unsloth/DeepSeek-R1-0528-Qwen3-8B-GGUF:Q4_K_XL-ctx64k`

`hf.co/unsloth/DeepSeek-R1-0528-Qwen3-8B-GGUF:Q4_K_XL-ctx64k` is the 64K-context derived tag that `auto-reasoning` actually routes to: `config/portal.yaml` carries it as that workspace's `model_hint` and as the Operator and User Advocate role in the `auto-council` chain, and it appears in several personas' `preferred_models` lists. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call plus a clean tool-result turn); the router reads one flag per model id, last entry wins, so a per-group split never took effect. The `PARAMETER num_ctx 65536` is baked into the derived tag because Ollama's chat completions ignore request-time `options.num_ctx`, so a per-workspace context cap has to be a distinct model id. Full model detail lives in the base tag's entry.

## Why

The grounding here is routing: `config/portal.yaml` proves the `-ctx64k` tag, not the base id, is what `auto-reasoning`, `auto-council`, and multiple personas reference, while `config/backends.yaml` fixes the `reasoning` group and `supports_tools: false`. The num_ctx mechanism is preserved because it explains why a derived tag exists at all — a context limit that cannot be passed at request time must be encoded in the model id.

---

### `hf.co/unsloth/GLM-4.7-Flash-REAP-23B-A3B-GGUF:UD-Q4_K_XL-ctx64k` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/unsloth/GLM-4.7-Flash-REAP-23B-A3B-GGUF:UD-Q4_K_XL-ctx64k` is the 64K-context derived tag that `config/portal.yaml` does not route as a workspace `model_hint`, and that no persona or variant selects: the `glm-coder` coding role is served by `auto-coding`'s `glm-coder` variant, whose `model_hint` is `glm-4.7-flash:Q4_K_M-ctx24k-agentic`. `config/backends.yaml` registers it under the `coding` group with `supports_tools: true`, the same group-level flag as its base tag. The `PARAMETER num_ctx 65536` is baked into the derived tag because Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx`, making a context cap a per-tag property. See the base tag's entry for the full REAP detail.

## Why

This derived tag's grounding is its `config/backends.yaml` entry, not a workspace `model_hint` or a persona selection — the `coding` group carries it with `supports_tools: true`, and nothing in `config/portal.yaml` or `config/personas/` resolves to it. Preserving the num_ctx mechanism is essential because it explains why the derived tag exists: the context window is encoded in the model id because the request-time option is ignored.

---

### `hf.co/unsloth/Magistral-Small-2509-GGUF:Q8_0-ctx64k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** the Strategist persona moved to K2-Horizon, the auto-reasoning default.

`hf.co/unsloth/Magistral-Small-2509-GGUF:Q8_0-ctx64k` is the 64K-context derived tag of the Magistral-Small-2509 general-pool entry, registered in `config/backends.yaml` under the `general` group with `supports_tools: false`, inheriting the base tag's verdict. The `PARAMETER num_ctx 65536` is baked into the tag because Ollama's chat completions ignore request-time `options.num_ctx`, so the context cap must be a distinct model id. It has no `config/portal.yaml` workspace binding, so this entry exists solely to satisfy backend registry parity and to give a long-context variant of a reasoning-capable model a pullable id. Full model detail lives in the base tag's entry.

## Why

The `general`-group placement and `supports_tools: false` are determined by `config/backends.yaml`, and the absence of any `config/portal.yaml` binding is itself the fact to record. The num_ctx mechanism is preserved because it explains why the derived tag was created at all — a context window that cannot be passed at request time has to be a separate model id.

---

### `hf.co/unsloth/Qwen-AgentWorld-35B-A3B-GGUF:UD-Q4_K_XL-ctx64k` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/unsloth/Qwen-AgentWorld-35B-A3B-GGUF:UD-Q4_K_XL-ctx64k` is the 64K-context derived tag of the AgentWorld world model, and it is the id `config/portal.yaml` actually serves: the `auto-agentic` lite variant carries it as its `model_hint` with a 65536 context limit for tool-calling, MCP, SWE, and env-simulation work where the full 80B model is unnecessary. `config/backends.yaml` registers it under both `general` and `coding` with `supports_tools: true`, matching the base tag. The `PARAMETER num_ctx 65536` is baked in because Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx`. Full model detail lives in the base tag's entry.

## Why

The distinguishing fact is routing: `config/portal.yaml` resolves the `auto-agentic` lite variant to this exact `-ctx64k` tag, not the base id, and `config/backends.yaml` confirms the dual-group `supports_tools: true`. The num_ctx mechanism is preserved because the long context window is the reason this derived tag was created, and it can only be encoded in the model id.

---

### `portal5/agentworld-35b:ud-q4_K_XL-ctx256k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** the Agentic Coder (Lite) persona moved to Laguna-XS-2.1.

`portal5/agentworld-35b:ud-q4_K_XL-ctx256k` is the full-native-context derived tag of the AgentWorld world model, added 2026-08-26 as the `model_hint` of the `auto-coding` `lite` variant, replacing the undersized `-ctx64k` tag. `config/backends.yaml` registers it in the `coding` group with `supports_tools: true`, verified live via a direct `/api/chat` tool-call probe (clean `tool_calls`, correctly typed arguments). `PARAMETER num_ctx 262144` is baked in via `portal models apply-params`. The separate `general`-group `-ctx64k` entry (used by `auto-agentic`'s lite variant, a different workspace) was left out of scope.

## Why

The `-ctx64k` tag silently capped real opencode agentic sessions well below their actual token usage, causing hard context-exceeded failures. This tag exists so the `auto-coding` `lite` variant runs at the model's true native context instead.

---

### `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx32k`

`hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx32k` is the 32K-context derived tag of the Qwen3.6-35B-A3B MoE, added 2026-08-31 as the `auto-data` primary (`BENCH_REWIRE_PLAN_V1` B3 / `PROPOSED_REASONING_OVERHAUL_V3`). `config/portal.yaml` routes `auto-data` to this tag, replacing `granite4.1:30b-ctx64k`, which drove a ~55GB resident working set and 96-97% memory pressure under the adaptive UAT (FINDINGS D2). `config/backends.yaml` registers it in the `reasoning` group with `supports_tools: true`, verified live via a direct `/api/chat` tool-call probe (clean `tool_calls`, correctly typed arguments). `PARAMETER num_ctx 32768` is baked in via `portal models apply-params` because Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx`. This MoE (3B active) runs 54.2 t/s measured on the M4 Pro versus 5-12 t/s for the dense 30-32B lane it replaces. `auto-reasoning` deliberately stays on `DeepSeek-R1-0528-Qwen3-8B` (5GB, never thrashed) for reasoning-group lineage diversity. Full model detail lives in the base tag's entry.

## Why

`auto-data` had been running a dense 30B model at 64K context as its churn default, which physically cannot fit alongside other resident models on 64GB unified memory. This tag encodes both the model swap and the 32K context cap that keeps the lane off the deep-lane memory profile; the deep lane (`qwen3.8:27b`, quality-exception, invoked on demand) is tracked separately.

---

### `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx32k`

`hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx32k` is the 32K-context derived tag of dense Qwen3.8-27B, added 2026-08-31 as the reasoning group's **Tier-2 deep lane** (`PROPOSED_REASONING_OVERHAUL_V3`). `config/portal.yaml` routes it as the `auto-reasoning` `deep` variant (`?variant=deep`) — a quality-exception lane for hard analysis, compliance deep-reviews, and math proofs where the dense model's wide margins on scientific reasoning and frontier knowledge (GPQA 89.2 / HLE 30.8 / LiveCodeBench v6 90.3 / TerminalBench 2.1 73.0) earn its speed cost. Slow by design and invoked deliberately, never as the churn default. `config/backends.yaml` registers it in the `reasoning` group with `supports_tools: true` (Ollama `/api/chat` tool probe clean); the `omlx-reasoning` group aliases it to `Qwen3.8-27B-oQ4e-mtp`, the MTP side-car checkpoint the `omlx-coding` group already serves (~18 t/s vs ~12 on the Ollama GGUF). `PARAMETER num_ctx 32768` is baked in because Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx`.

## Why

`PROPOSED_REASONING_OVERHAUL_V3` splits the reasoning group into a fast Tier-1 default lane and a slow Tier-2 deep lane. This tag is the Tier-2 entry: a dense model wired behind an explicit `?variant=` selector (the Layer-1 intent classifier has no depth signal), with the 32K cap sized so it fits resident once alone while tier-1 weights are evicted.

---

### `nemotron-cascade-2:30b-a3b-q4_K_M-ctx32k` — DROPPED

**DROPPED 2026-08-31.** Lost the `auto-compliance` challenger evaluation: on a
10-question framework-lookup probe it produced the *worst* fabrication of the
three candidates — confident regulatory text with **invented PCI-SSC verbatim
quotes and fake source URLs** (e.g. a fully specified fake "Requirement 15.7"),
which is the single most dangerous behavior for a compliance analyst. Removed
from `config/backends.yaml`; the `bench-cascade2-compliance` workspace and the
`ollama` tag are deleted. `auto-compliance` runs dense Qwen3.8-27B. History
retained below.

`nemotron-cascade-2:30b-a3b-q4_K_M-ctx32k` was the 32K-context derived tag of NVIDIA Nemotron-Cascade-2-30B-A3B (MoE, ~3B active, ~24GB, `shiny-plan`/`bartowski` GGUF via `ollama create`), added 2026-08-31 as the **auto-compliance challenger** (`BENCH_REWIRE_PLAN_V1` B1). `config/backends.yaml` registers it in the `reasoning` group with `supports_tools: true` (Ollama `/api/chat` tool probe clean). `config/portal.yaml` binds it only to the `bench-cascade2-compliance` eval workspace (`PROMOTE_POLICY=confirm`), not to production. Its published IFBench 82.9 / ArenaHard 83.5 lead the class — the instruction-following and structured-document strength that compliance gap-analysis needs. The bench context: `granite-4.1-8b` (the incumbent) fabricated a NERC CIP requirement and a source URL on a basic lookup, and `qwen3.6-35b-a3b` did the same; only dense `Qwen3.8-27B` correctly refused. The bench (compliance persona-matrix + the 33 rows in `tests/uat_adaptive/DEFERRED_COMPLIANCE_RUN.txt`) decides whether cascade-2's instruction-following plus the workspace's `web_search`/`read_pdf` tools produce grounded answers or the same parametric-recall fabrication. `PARAMETER num_ctx 32768` is baked in because Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx`.

## Why

The compliance lane's incumbent (granite-4.1-8b) hallucinates regulations, so a challenger was warranted — but strong published instruction-following scores (IFBench 82.9 / ArenaHard 83.5) did not translate to grounded compliance answers: cascade-2 fabricated authoritative-looking citations. The decisive comparison was fabrication rate on framework-lookup questions, not benchmark scores, and cascade-2 failed it hardest.

---

### `huihui_ai/Qwen3.6-abliterated:27b-ctx8k`

`huihui_ai/Qwen3.6-abliterated:27b-ctx8k` is the 8K-context derived tag of the Qwen3.6-abliterated 27B model, registered in `config/backends.yaml` under both the `general` and `creative` groups with `supports_tools: true`. It was an earlier `auto-general-uncensored` hint (8192 context); that seat is now `Inkling-2-Mini-abliterated-oQ4e-mtp`. The `PARAMETER num_ctx 8192` is baked into the tag because Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx`. Full model detail lives in the base `:27b` entry.

## Why

`config/backends.yaml` confirms the dual-group `supports_tools: true`. The tag is no longer the `auto-general-uncensored` hint. The num_ctx mechanism is preserved because it explains why the 8K variant exists apart from the base id.

---

### `huihui_ai/Qwen3.6-abliterated:27b-ctx32k`

`huihui_ai/Qwen3.6-abliterated:27b-ctx32k` is the 32K-context derived tag of the Qwen3.6-abliterated 27B model (same weights as the ctx8k tag — 0 extra bytes), minted 2026-11-24 for the persona roster's migration off `-ctx8k` `preferred_models`. `config/backends.yaml` registers it under the `general` and `creative` groups with `supports_tools: true` beside the ctx8k twin, and the `omlx-coding` alias block maps it onto `Huihui-Qwen3.6-27B-abliterated-MLX-4bit`. No workspace `model_hint` pins it; the production personas that list it in `preferred_models` (dailydriver, gemma_fast, gemma_e4b, documentationarchitect, techwriter, phi4specialist, toolcomposer, personalassistant) are its consumers.

## Why

Registering the twin in the ctx8k tag's groups with the same oMLX alias is what keeps every persona reference resolvable on both engines — an unregistered preferred_model is a silent no-op for hint validation. Full model detail stays in the base `:27b` entry; this section records only the derived-id registration and its consumers.

---

### `huihui_ai/baronllm-abliterated:latest-ctx8k` — DROPPED (2026-12-04, operator)

**Removed 2026-12-04:** the `latest-ctx8k` tag (4.92 GB, sole survivor of the group — the `:latest` base was `ollama rm`'d 2026-09-12) was deregistered from the `security` and `creative` groups. No workspace or persona hints it: the uncensored seat moved to `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k` on 2026-11-24. The baked `PARAMETER num_ctx 8192` died with the tag.

## Why

Nothing routes to this tag since 2026-11-24, so the registry entry was dead weight; the 2026-12-04 operator cleanup round approved removing the whole group.

---

### `huihui_ai/gemma-4-abliterated:E2b-qat-ctx8k` — DROPPED (not installed; pruned 2026-10-28)

`huihui_ai/gemma-4-abliterated:E2b-qat-ctx8k` is the 8K-context derived tag of the Gemma4-E2B QAT abliterated security model, registered in `config/backends.yaml` under the `security` group with `supports_tools: true`. The `PARAMETER num_ctx 8192` is baked into the tag because Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx`, making a per-workspace context cap a distinct model id. It has no standalone `config/portal.yaml` workspace binding of its own; its base `E2b-qat` tag carries the `bench-e2b-pentest` and `bench-exec-reasoning` roles. Full model detail lives in the base tag's entry; this tag exists to satisfy registry parity and to provide a capped variant.

## Why

The `security`-group placement with `supports_tools: true` is asserted directly by `config/backends.yaml`, and the absence of an independent `config/portal.yaml` binding is itself the fact to record — the derived tag is a parity entry, not a routed workspace model. The num_ctx mechanism is preserved because it explains why the tag was created: a context limit that cannot be passed at request time must be a separate model id.

---

### `huihui_ai/qwen3.5-abliterated:9b-ctx64k`

`huihui_ai/qwen3.5-abliterated:9b-ctx64k` is the 64K-context Qwen3.5-abliterated tag, registered in both `general` and `security` with `supports_tools: true`. `config/portal.yaml` retains it for the `auto-security` `redteam` and `purpleteam` variants, each with `context_limit: 32768`; `purpleteam-deep` now uses the Inkling abliterated tag. Ollama’s baked `PARAMETER num_ctx 65536` is part of this tag.

## Why

The current variant hints preserve the redteam and purpleteam bindings but no longer route the deep chain through this tag.

---

### `huihui_ai/qwen3.5-abliterated:9b-ctx8k`

`huihui_ai/qwen3.5-abliterated:9b-ctx8k` is the 8K-context Qwen3.5-abliterated tag, registered in both `general` and `security` with `supports_tools: true`. The top-level `auto` workspace routes to this tag; no current `auto-security` variant does. Ollama bakes `PARAMETER num_ctx 8192` into the tag because request-time `options.num_ctx` is ignored.

## Why

The current portal hint keeps the 8K tag on the `auto` workspace; auto-security uses separate variant-specific hints.

---

### `huihui_ai/tongyi-deepresearch-abliterated:latest-ctx64k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

`huihui_ai/tongyi-deepresearch-abliterated:latest-ctx64k` is the 64K-context derived tag of the deepresearch abliterated model, and it is the id `config/portal.yaml` serves through the `auto-research` workspace `model_hint` with a 65536 context limit. `config/backends.yaml` registers it under the `reasoning` group with `supports_tools: true`. The `PARAMETER num_ctx 65536` is baked into the tag because Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx`, so the research lane's long context window is a distinct model id. Full model detail lives in the base `huihui_ai/tongyi-deepresearch-abliterated` entry; this tag exists to give web research the context it needs.

## Why

The `auto-research` routing in `config/portal.yaml` is the decisive binding — the base id has no workspace of its own, so this derived tag is what actually serves research traffic — and `config/backends.yaml` confirms the `reasoning` group and `supports_tools: true`. The num_ctx mechanism is preserved because it explains why the derived tag exists: a long context window that cannot be passed at request time must be a separate model id.

---

### `lfm2.5:8b-ctx8k`

`lfm2.5:8b-ctx8k` is the derived tag of `lfm2.5:8b` with `PARAMETER num_ctx 8192` baked in via the `apply-params` command, needed because Ollama's `/v1/chat/completions` drops request-time `options.num_ctx`. `config/backends.yaml` lists it in `group: general` and `group: security` with `supports_tools: true`, mirroring its parent. `config/portal.yaml` makes it the `auto-music` workspace `model_hint` with `context_limit: 8192`, so music generation runs against the capped tag rather than the full-context base. Base model detail lives in the parent unit.

## Why

The ctx8k variant is the tag the music lane actually serves, so the grounding is the two group registrations plus the auto-music model_hint and its matching context_limit. Keeping the parent cross-listing explicit explains why both groups carry the same tool flag. The baked-cap mechanism is stated because the endpoint cannot take the bound at request time.

---

### `lfm2.5:8b-ctx16k`

`lfm2.5:8b-ctx16k` is the 16384-token derived tag of `lfm2.5:8b` (same weights as the ctx8k tag — 0 extra bytes), minted 2026-11-24 when the music lane moved off the 8k seat: the 8-tool music loop plus lyrics overflowed the window. `config/backends.yaml` registers it with `supports_tools: true` in the `general` and `security` groups, mirroring the ctx8k twin; `config/portal.yaml` makes it the `auto-audio::music` variant `model_hint` with `context_limit: 16384`. Base model detail lives in the parent unit.

## Why

The upgrade is a window-only seat change; registering in the ctx8k twin's two groups keeps the hint resolvable inside `auto-audio`'s `[vision, general]` routing path, and the baked-cap mechanism is unchanged — the endpoint cannot take the bound at request time.

---

### `omnicoder2:9b-q4_k_m-ctx8k`

`omnicoder2:9b-q4_k_m-ctx8k` is the derived tag of `omnicoder2:9b-q4_k_m` with `PARAMETER num_ctx 8192` baked in via the `apply-params` command, required because Ollama's `/v1/chat/completions` drops request-time `options.num_ctx`. `config/backends.yaml` registers it in `group: coding` with `supports_tools: true` (the general-group entry carries the untagged base only). `config/portal.yaml` sets it as the auto-coding `uncensored` variant `model_hint` with `context_limit: 8192`, so the one-shot uncensored codegen lane runs on the capped id. Base model detail lives in the parent unit.

## Why

The ctx8k variant is the tag the auto-coding uncensored lane actually serves, so the grounding is the coding-group registration plus the uncensored variant's `model_hint` and `context_limit`. Stating that general carries only the untagged id explains why the derived tag is absent there. The bake-in mechanism is kept because the endpoint cannot take the context bound per request.

---

### `portal5/omnicoder2-9b:q4_K_M-ctx256k`

`portal5/omnicoder2-9b:q4_K_M-ctx256k` is the full-native-context derived tag of `omnicoder2:9b-q4_k_m`, added 2026-08-26 as the `model_hint` of the `auto-coding` `uncensored` variant, replacing the severely undersized `-ctx8k` tag. `config/backends.yaml` registers it in `group: coding` with `supports_tools: true`, verified live via a direct tool-call probe (clean `tool_calls`, correctly typed arguments). `PARAMETER num_ctx 262144` is baked in via `portal models apply-params`.

## Why

An 8K context was far too small for real opencode/agentic use (tool-call round-trips alone can exceed it); this tag brings the uncensored one-shot codegen lane up to the model's true native context, matching the fix applied to the rest of the `auto-coding` variant lineup.

---

### `phi4-mini-reasoning:latest-ctx24k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

`phi4-mini-reasoning:latest-ctx24k` is the derived tag of `phi4-mini-reasoning:latest` with `PARAMETER num_ctx 24576` baked in via the `apply-params` command, required because Ollama's `/v1/chat/completions` drops request-time `options.num_ctx`. `config/backends.yaml` registers it in `group: reasoning` with `supports_tools: false`, matching its parent. It was the `auto-math` workspace `model_hint` (with `context_limit: 24576`) until 2026-10-18; auto-math now serves `glm-4.7-flash:Q4_K_M-ctx24k`. See the parent unit for the RL math-specialist background and the `:math` bench warning.

## Why

The ctx24k variant is the exact tag the auto-math lane serves, so the grounding is the reasoning-group registration plus the workspace `model_hint` and its matching `context_limit`. Keeping the supports_tools false flag explicit preserves the parent's non-tooling nature. The bake-in mechanism is stated because the endpoint cannot apply the context bound per request.

---

### `phi4-reasoning:plus-ctx32k` — DROPPED (not installed; pruned 2026-10-28)

`phi4-reasoning:plus-ctx32k` is the derived tag of `phi4-reasoning:plus` with `PARAMETER num_ctx 32768` baked in via the `apply-params` command. `config/backends.yaml` registers it in `group: coding` with `supports_tools: true`, but a comment there states it is intentionally NOT added to `group: reasoning` — confirmed to crash Ollama's llama-server on load, so it must stay unreachable from any production workspace until the crash resolves upstream. Its registration exists for catalog parity only. No `config/portal.yaml` workspace references the tag.

## Why

This derived tag is the exception case: registered in the coding backend for completeness while barred from the reasoning group where the base model's tooling would otherwise place it. Grounding to the backends.yaml registration and its crash comment makes the do-not-use status a config fact rather than prose. The parity-only nature is why no portal.yaml wiring exists for it.

---

### `qwen3-coder-next:latest-ctx64k` — RETIRED (2026-10-22, operator)

`qwen3-coder-next:latest-ctx64k` is the derived tag that bakes `PARAMETER num_ctx 65536` into `qwen3-coder-next:latest` via the `apply-params` command in `portal/platform/inference/cli/models.py`. `config/backends.yaml` registers it in `group: coding` (`ollama-coding`) with `supports_tools: true`. `config/portal.yaml` pins it as the `model_hint` of the heavy auto-coding variant with `context_limit: 65536`, so every long-horizon agentic session runs against the capped tag. The derivation exists because the pipeline talks to Ollama's `/v1/chat/completions`, which ignores request-time `options.num_ctx`; the cap must be baked into the model at creation, not requested per call. See the base tag's unit for architecture and benchmark context.

## Why

The heavy auto-coding variant is the only production workspace that references this tag, and its `context_limit` must match the baked `PARAMETER num_ctx` exactly or the KV-cache reservation silently widens past the workspace's declared intent. Grounding the tag in `apply-params` and the workspace pin makes the derivation mechanism traceable to the code that creates it and to the config that consumes it.

---

### `portal5/qwen3-coder-next:latest-ctx256k` — RETIRED (2026-10-22, operator)

`portal5/qwen3-coder-next:latest-ctx256k` is the full-native-context derived tag of `qwen3-coder-next:latest`, added 2026-08-26 as the `model_hint` of the `auto-coding` `heavy` variant, replacing the undersized `-ctx64k` tag. `config/backends.yaml` registers it in `group: coding` (`ollama-coding`) with `supports_tools: true`, verified live via a direct tool-call probe (clean `tool_calls`, correctly typed arguments). `PARAMETER num_ctx 262144` is baked in via `portal models apply-params`.

## Why

The `-ctx64k` cap was undersized for real opencode agentic requests (observed up to ~87K tokens); confirming the native 262144 window costs only ~1GB more memory over the capped tag made raising it to full native context the correct fix, matching the change applied across the rest of the `auto-coding` lineup.

---

### `qwen3-coder:30b-a3b-q4_K_M-ctx256k` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`qwen3-coder:30b-a3b-q4_K_M-ctx256k` is the derived tag of `qwen3-coder:30b-a3b-q4_K_M` with `PARAMETER num_ctx 262144` (the model's full native context) baked in, required because Ollama's `/v1/chat/completions` drops request-time `options.num_ctx`. `config/backends.yaml` registers it in `group: coding` with `supports_tools: true`; the `omlx-coding` `aliases` block maps it to the oMLX `Qwen3-Coder-30B-A3B-Instruct-4bit` model. `config/portal.yaml` pins it as the `auto-coding` default-variant `model_hint` with `context_limit: 262144`. Base model detail lives in the parent unit.

## Why

`6e950785` raised every `auto-coding` *variant* to full native context but left the *default* variant at `-ctx16k` — normally masked because the default is oMLX-served at native context, but the 16k cap silently truncated agentic tool-loop sessions on the Ollama fallback path (the path taken when the host oMLX server wedges, per `fb37b93`). This tag closes that gap, matching the rest of the lineup; the grounding is the coding-group registration plus the `auto-coding` `model_hint`/`context_limit` pin and the omlx alias.

---

### `qwen3-coder:30b-a3b-q4_K_M-ctx16k`

`qwen3-coder:30b-a3b-q4_K_M-ctx16k` is the derived tag of `qwen3-coder:30b-a3b-q4_K_M` with `PARAMETER num_ctx 16384` baked in via the `apply-params` command, required because Ollama's `/v1/chat/completions` drops request-time `options.num_ctx`. `config/backends.yaml` registers it in `group: coding` with `supports_tools: true`; the `omlx-coding` `aliases` block maps it to the oMLX `Qwen3-Coder-30B-A3B-Instruct-4bit` model. `config/portal.yaml` no longer pins it to a workspace; it remains a registered coding tag — many coding personas list it in `preferred_models`. (`auto-cad` used it from TASK_CAD_MODULE_OVERHAUL_V1 Phase 1 until TASK_CAD_ARM_REDEVELOP_V1 P4 moved it to the `-ctx32k` tag below — 8k had been too tight for the structured-intermediate JSON payloads and the self-correction loop.) (`auto-coding` moved to the `-ctx256k` tag above.) Base model detail lives in the parent unit.

## Why

The ctx16k variant is still a registered coding-group tag and a coding-persona `preferred_models` entry, so the grounding is the coding-group registration plus those persona references. The omlx alias is recorded because it lets the same GGUF hint reach the oMLX backend. The bake-in mechanism is stated because the endpoint cannot take the context bound per request.

---

### `qwen3-coder:30b-a3b-q4_K_M-ctx32k`

`qwen3-coder:30b-a3b-q4_K_M-ctx32k` is the derived tag of `qwen3-coder:30b-a3b-q4_K_M` with `PARAMETER num_ctx 32768` baked in via the `apply-params` command (`ollama show` confirms `num_ctx 32768`), required because Ollama's `/v1/chat/completions` drops request-time `options.num_ctx`. `config/backends.yaml` registers it in `group: coding` with `supports_tools: true` (the same base-model tool-call verdict as its ctx16k/ctx256k siblings); the `omlx-coding` `aliases` block maps it to the oMLX `Qwen3-Coder-30B-A3B-Instruct-4bit` model. `config/portal.yaml` pins it as the `auto-cad` workspace `model_hint` with `context_limit: 32768` (TASK_CAD_ARM_REDEVELOP_V1 P4, 2026-10-06): the redeveloped CAD toolset (`generate_part` + six `cad_*` tools + the existing set = 20 tool schemas) plus the system prompt measured 5193 tokens of fixed overhead, 31.7 % of the old 16384 window. Base model detail lives in the parent unit.

### `qwen3-coder:30b-a3b-q4_K_M-ctx8k` — DROPPED (not installed; pruned 2026-10-28)

`qwen3-coder:30b-a3b-q4_K_M-ctx8k` is the derived tag of `qwen3-coder:30b-a3b-q4_K_M` with `PARAMETER num_ctx 8192` baked in via the `apply-params` command, needed because Ollama's `/v1/chat/completions` discards request-time `options.num_ctx`. `config/backends.yaml` registers it in `group: coding` with `supports_tools: true`. **No longer the `auto-cad` production `model_hint`** — TASK_CAD_MODULE_OVERHAUL_V1 Phase 1 bumped `auto-cad` to the `-ctx16k` tag (see above); this tag is retained because `config/portal.yaml`'s `bench-cad-prior` eval workspace (Phase 8's "what-was" reference arm — the old tool loop without `generate_scad`, used to isolate how much the Phase 0-7 tooling alone moved outcomes) deliberately pins the old ctx8k tag to reproduce the pre-overhaul baseline. Parent model detail lives in the base unit.

## Why

The ctx8k variant is now the tag the `bench-cad-prior` eval-only reference arm serves, not a production lane, so the grounding is the coding-group registration plus that workspace's `model_hint` and matching `context_limit`. The single-group placement contrasts with the parent's general/coding split, which is why the tool flag here is simply true. The bake-in mechanism is kept because the endpoint cannot apply the context bound per request. Keeping this tag registered (rather than removing it once auto-cad moved off it) is what lets the prior-harness bench arm exist at all.

---

### `qwen3-vl:32b-ctx8k` — DROPPED (2026-12-04, operator)

**Removed 2026-12-04:** the tag was deregistered from the `vision` group and its ~21 GB of blobs deleted from disk (they were separate from `qwen3-vl:32b`'s — not a shared-weight derivation). `auto-vision` had already moved to the `qwen3-vl:32b-ctx16k` twin on 2026-11-24: image turns plus the five vision tools overflowed the 8k window. The rest of this section is retained history.

`qwen3-vl:32b-ctx8k` is the context-capped derivation of `qwen3-vl:32b` that bakes `PARAMETER num_ctx 8192` into the tag so the vision lane does not reserve a full native context window per request. `config/backends.yaml` lists it under `group: vision` (`ollama-vision`) with `supports_tools: true`, and `config/portal.yaml` wires it as the `model_hint` of the `auto-vision` workspace whose `context_limit` is `8192`. The tag exists because Ollama's `/v1/chat/completions` drops request-time `options.num_ctx`, so a per-workspace cap has to be a distinct model tag rather than a request option. The production vision workspace therefore always runs the capped tag, never the uncapped base.

## Why

This entry exists to record that the vision lane's context is controlled by the derived tag, not by request options, and to bind that fact to the two config files that make it true: the `vision` group entry and the `auto-vision` workspace pin. Without the tag, every vision request would reserve context far beyond the workspace's declared limit and evict other models from memory.

---

### `qwen3-vl:32b-ctx16k`

`qwen3-vl:32b-ctx16k` is the 16384-token derived tag of `qwen3-vl:32b` (same weights as the ctx8k tag — 0 extra bytes), minted 2026-11-24 when `auto-vision` moved off the 8k seat: image turns plus the lane's five vision tools overflowed the window. `config/backends.yaml` registers it under the `vision` group with `supports_tools: true`; `config/portal.yaml` wires it as the `auto-vision` `model_hint` with `context_limit: 16384`, and the vision personas (`chartanalyst`, `codescreenshotreader`, `diagramreader`, `gemma4e4bvision`, `ocrspecialist`, `whiteboardconverter`) list it in `preferred_models`.

## Why

A window-only seat change with the same baked-cap mechanism as its ctx8k sibling; the `vision` group entry plus the `auto-vision` pin are the two config facts that make the declared 16K window real on the serving path.

---

### `supergemma4-26b-uncensored:Q4_K_M-ctx64k`

`supergemma4-26b-uncensored:Q4_K_M-ctx64k` is the context-capped derivation of the base `supergemma4-26b-uncensored:Q4_K_M`, baked with `PARAMETER num_ctx 65536`. `config/backends.yaml` lists it with `supports_tools: true` in every group (verified 2026-09-25 by a neutral native tool-call probe — 3/3 single-call, 3/3 multi-turn exec-shaped runs with no loop at purpleteam-exec's sampling; the 2026-06-27 UAT loop that set it false was measured under the old /v1 delivery at 1.0/1.0); the router reads one flag per model id, last entry wins, so a per-group split never took effect. `config/portal.yaml` pins the tag as the `model_hint` of the auto-security `redteam-deep` and `purpleteam-exec` variants, each with `context_limit: 65536`. The 64K window is therefore the standard context for the security chain, not the base tag.

## Why

The security chain runs on the capped tag. Its tool flag is `true` since the 2026-09-25 re-verification (3/3 single-call, 3/3 multi-turn exec-shaped runs, no loop). Grounding the tag to its two group entries and to the two workspace pins that consume it ties the context cap and the tool posture to the exact config lines that set them.

---

### `sylink/sylink:8b-ctx8k` — DROPPED (not installed; pruned 2026-10-28)

`sylink/sylink:8b-ctx8k` is the context-capped derivation of `sylink/sylink:8b` with `PARAMETER num_ctx 8192` baked into the tag. `config/backends.yaml` registers it under `group: security` (`ollama-security`) with `supports_tools: false`, inheriting the base model's no-native-tool-calling posture. Unlike the base tag, which `config/portal.yaml` references as the `model_hint` of the `bench-sylink-8b` and `bench-sylink` eval workspaces, the `-ctx8k` tag currently has no live `model_hint`; the auto-security `blueteam` variant points at `granite4.1:8b-ctx8k` instead. The tag is retained for a future workspace that wants the 8K-capped SYLink.

## Why

The `-ctx8k` tag is the rare case of a declared backend model with no production consumer: every workspace that would use SYLink at 8K context either retired the model from the lane or moved to `granite4.1:8b-ctx8k`. Grounding to the security-group entry and to the absence of a portal.yaml `model_hint` documents both that the tag is real and that nothing routes to it, so a future promotion is a deliberate decision rather than an assumption.

---

---

## oMLX evaluation backend (P5-FUT-013 Phase 1)

### `Qwen3-Coder-30B-A3B-Instruct-4bit`

`Qwen3-Coder-30B-A3B-Instruct-4bit` is the 4-bit MLX conversion of Qwen3-Coder-30B-A3B-Instruct (mlx-community) served by the oMLX evaluation backend. `config/backends.yaml` registers it in the `omlx` group's `omlx-local` backend and in `omlx-coding` (group `coding`), both with `supports_tools: true`; the `omlx-coding` `aliases` block maps the production GGUF hint `qwen3-coder:30b-a3b-q4_K_M-ctx16k` onto this oMLX name. Phase-0 probes measured decode 91.4 t/s versus 62.8 for the GGUF ctx16k tag, agentic-prefix warm TTFT 4.5x with verified cache hits, structured `tool_calls` PASS, and JSON-schema PASS. No `config/portal.yaml` workspace pins it directly.

## Why

Grounding anchors the model to the two omlx registrations that serve it and to the aliases block that lets the production GGUF hint reach oMLX unchanged. The Phase-0 probe numbers are kept as measured results, not config facts, and the unit notes the absence of any portal.yaml wiring so the eval-only role stays explicit.

### `Qwen3.8-27B-oQ4e-mtp`

`Qwen3.8-27B-oQ4e-mtp` (`txgsync/Qwen3.8-27B-oQ4e-mtp` on Hugging Face) is a 4-bit MLX side-car checkpoint for Qwen3.8-27B that ships real `mtp.*` weight tensors, quantized via oMLX's oQ4e mixed-precision format. It was added 2026-08-14 to replace `mlx-community/Qwen3.8-27B-4bit` in this role: that plain conversion — and the upstream `Qwen/Qwen3.8-27B` release itself — ships no MTP head at all, confirmed at the `model.safetensors.index.json` tensor-name level, so setting `mtp_enabled: true` on it in oMLX's `~/.omlx/model_settings.json` silently no-ops (oMLX logs "config declares mtp heads but checkpoint ships no mtp.* weights; MTPModule attachment skipped"). This checkpoint requires oMLX 0.6.0.dev1's MTPLX side-car MTP import path. `config/backends.yaml` registers it in the `omlx-coding` entry (group `coding`, `priority: 10`) with `supports_tools: true`, live-audited via a direct tool-call probe (clean `tool_calls`, correctly typed arguments); the `aliases` block maps the existing bench-lane GGUF hint `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M` (used by the `bench-qwen38-27b` workspace in `config/portal.yaml`) onto this oMLX name. With `mtp_enabled: true` set, the MTP path activates and was measured live at 17.5-18.6 tok/s versus 12.25 tok/s on the Ollama GGUF baseline (~1.45x), same prompt/hardware/session, with a 60-65% MTP draft-accept rate.

## Why

Grounding anchors the model to its oMLX registration, the alias that lets the existing bench-lane GGUF hint reach it unchanged, and the specific reason it replaces the prior plain conversion — a checkpoint-level MTP-weights gap, not a config mistake, verified by inspecting the safetensors index rather than assumed from the model card. The measured tok/s and accept-rate numbers are kept as measured results, not config facts.

### `Huihui-Qwen3.6-27B-abliterated-MLX-4bit`

`Huihui-Qwen3.6-27B-abliterated-MLX-4bit` is the 4-bit MLX conversion of huihui-ai's refusal-orthogonalized Qwen3.6-27B, served by the oMLX backend. `config/backends.yaml` registers it in the `omlx-coding` entry (`group: coding`, `priority: 10`) with `supports_tools: true` (2026-10-21 re-screen; unverified until the kit probe). It became the think-off A/B winner for `auto-coding::uncensored-agentic` and the interim `auto-spl` seat on 2026-10-22 (arm A PASS, arm B think-on failed); card instruct sampling is 0.7/0.8/20 with min_p 0, presence_penalty 1.5 and repeat_penalty 1.0.

## Why

The 2026-10-22 coder-seat screen needed an uncensored 27B that runs with the full stack up; this conversion passed the think-off arm where the retired Qwen3-Coder-Next abliterated seat required the stack down. The SPL seat reuses it only as an interim — dedicated SPL research is still owed.

### `gemma-4-e4b-it-4bit` — DROPPED (disk cleanup 2026-08-10, no production route; see config/UNUSED_MODELS_20260810.md)

`gemma-4-e4b-it-4bit` is registered in `config/backends.yaml` under the `omlx` group with `supports_tools: true`, served by the oMLX evaluation backend (`type: omlx`). It is the MLX conversion (mlx-community, 4-bit) of gemma-4-e4b-it. Phase-0 probes measured roughly 74 t/s decode versus about 49 t/s for the GGUF `gemma4:e4b-it-qat` (~1.4x), a 3.5x warmer TTFT, and a structured `tool_calls` PASS via Gemma `<start_function_call>` parsing, with JSON-schema PASS and one reproducible self-recovering livelock on unconstrained-to-constrained transitions.

## Why

The `omlx` group registration in `config/backends.yaml` is the model's only config grounding — it is a holding group with no workspace routing reference, so the backend entry carries the id, the tool flag, and the oMLX type. The probe numbers are institutional knowledge from the oMLX evaluation phase and are kept because they justify the `supports_tools: true` decision recorded in the entry.

### `supergemma4-26b-abliterated-multimodal-mlx-4bit` — DROPPED (disk cleanup 2026-08-10; also confirmed a checkpoint mismatch vs the redteam-deep/purpleteam-exec RBP variants — see unit-model-catalog-huihui-ai-huihui-qwen3-5-9b-abliterated-mlx-4bit and config/UNUSED_MODELS_20260810.md)

`supergemma4-26b-abliterated-multimodal-mlx-4bit` is a VLM-shaped 4-bit MLX conversion of the abliterated supergemma4-26b fine-tune, registered in `config/backends.yaml` under `group: omlx` (`omlx-local`) with `supports_tools: true`. The group's live-probe notes attribute the tool_call PASS to the VLM engine because the fine-tune crashes text-only `mlx_lm`; oMLX's VLM engine is the only serving path. Phase-0 Gate-6 confirmed coherent generation plus structured `tool_calls`. It is an evaluation candidate for the auto-security redteam and purpleteam variants, which remain on the GGUF `supergemma4-26b-uncensored:Q4_K_M` family for production.

## Why

This model's `supports_tools: true` is meaningful only together with the serving-path constraint: native tool calling works exclusively through the VLM engine because text-only `mlx_lm` crashes on the fine-tune. Grounding the flag to the `omlx-local` entry and the engine requirement prevents the model from being mis-assumed safe to serve elsewhere, and marks its role as evaluation candidate rather than production.

### `Qwen3-VL-32B-Instruct-4bit` — DROPPED (disk cleanup 2026-08-10, no production route — vision served by ollama-vision instead; see config/UNUSED_MODELS_20260810.md)

`Qwen3-VL-32B-Instruct-4bit` is a 4-bit MLX conversion of Qwen3-VL-32B-Instruct registered in `config/backends.yaml` under `group: omlx` (`omlx-local`) with `supports_tools: false` — the group's live-probe notes record a passing vision probe, not structured tool calling. The `omlx` holding group carries no `workspace_routing` reference, so traffic reaches the model only through the tier-3 absolute fallback. Phase-0 Gate-6 recorded a 7.7s load and correct image understanding via OpenAI `image_url` parts. It is an evaluation candidate for the `auto-vision` lane, whose production primary is the GGUF `qwen3-vl:32b` family, and must clear a migration gate before any promotion.

## Why

The oMLX entry's `supports_tools: false` is easy to misread as a vision failure; in fact the vision probe passed and only tool-calling is disclaimed. Grounding the flag against the `omlx-local` entry and noting the holding group's lack of `workspace_routing` makes both the capability boundary and the reachability boundary explicit, and prevents a future reader from wiring the model into a production lane by mistake.

### `Qwen3.6-27B-oQ8-mtp` — DROPPED (disk cleanup 2026-08-10, 28GB reclaimed; Phase-4 MTP-enablement reference numbers preserved below if that plan is revisited — see config/UNUSED_MODELS_20260810.md)

`Qwen3.6-27B-oQ8-mtp` is the oQ-quantized Qwen3.6-27B with a merged Lightning MTP head (built during the 2026-05-28 re-eval), served by the oMLX evaluation backend. `config/backends.yaml` registers it in the `omlx` group's `omlx-local` backend with `supports_tools: false`. Phase-0 Gate-2b with the toggle verified against the server log measured MTP off 8.1-8.4 t/s versus on 18.0-20.5 t/s — a 2.22-2.47x speedup at 82-95% draft acceptance. It is the reference artifact for Phase-4 MTP enablement on coding and security primaries, and no `config/portal.yaml` workspace consumes it.

## Why

Grounding anchors the model to the single `omlx-local` registration whose supports_tools false flag reflects its eval-only role, and records that no portal.yaml workspace references it. The MTP speedup figures are kept as the institutional evidence behind the Phase-4 plan — they are a measured probe result, not a config-derived claim, so they are stated as measurements.

### `Llama-3.2-3B-Instruct-8bit` — DROPPED (disk cleanup 2026-08-10, eval-continuity only, no production route; see config/UNUSED_MODELS_20260810.md)

`Llama-3.2-3B-Instruct-8bit` is the 8-bit MLX conversion of Llama-3.2-3B-Instruct (mlx-community), the cross-eval continuity model (2026-04-25 bake-off, 2026-05-28 re-eval, 2026-08-02 Phase-0). `config/backends.yaml` registers it in the `omlx` group's `omlx-local` backend with `supports_tools: false`. Phase-0 measured 62 t/s decode, 7.0x warm TTFT, and a JSON-schema PASS, but tool calling FAILS — bare JSON emitted in content, an oMLX Llama parser gap versus Ollama/llama.cpp — so Llama-family models are not migrated to oMLX tool paths until the parser handles them. It is not referenced by any `config/portal.yaml` workspace; it exists for eval continuity, not serving.

## Why

This unit grounds the MLX Llama model to the single `omlx-local` registration in backends.yaml, where the supports_tools false flag is the load-bearing fact, and records that no portal.yaml workspace consumes it. The Phase-0 measurements are kept as the institutional evidence behind the do-not-migrate note, which is a parser limitation rather than a model quality judgement.

### `Phi-4-reasoning-plus-MLX-4bit` — DROPPED (disk cleanup 2026-08-10, was already do-not-migrate on a tool-calling template defect; see config/UNUSED_MODELS_20260810.md)

`Phi-4-reasoning-plus-MLX-4bit` is the 4-bit MLX conversion of Phi-4-reasoning-plus (lmstudio-community), probed as a candidate refuge for the GGUF crash. `config/backends.yaml` registers it in the `omlx` group's `omlx-local` backend with `supports_tools: false`; the group's header comment marks Phi-4-reasoning-plus a degenerate-output FAIL — registered but do-not-migrate until the template issue resolves. Phase-0 Gate-6 reproduced special-token leakage and incoherent output under the default chat template, so it is not production-viable as probed. The registration keeps the id known without letting any workspace route to it.

## Why

Grounding anchors the model to the single `omlx-local` registration whose supports_tools false flag and degenerate-output comment are the authoritative statement of its status, replacing the doc-only claim. The Phase-0 Gate-6 result is kept as the institutional evidence behind the do-not-migrate note, which is a chat-template defect, not a model-quality judgement.

---

### `portal5/laguna-xs21:q4_K_M-ctx128k`

`portal5/laguna-xs21:q4_K_M-ctx128k` is the `model_hint` of `config/portal.yaml`'s auto-coding `laguna` variant: the Ollama library `laguna-xs-2.1` (Poolside Laguna-XS-2.1, 33B-A3B MoE, Q4_K_M, ~20GB) with `RENDERER`/`PARSER poolside-v1` and `PARAMETER num_ctx 131072` baked in. `config/backends.yaml` registers it in the coding Ollama group with `supports_tools: true`, and the `omlx-coding` alias maps it to `Laguna-XS-2.1-4bit`, so oMLX serves the seat and this tag is the fallback.

## Why

The seat needs the full 128K window (real opencode prompts reached 87,665 tokens), and request-time `num_ctx` is ignored, so it is baked. It is the fallback rather than the primary because Ollama 0.34.2's Laguna parser returns HTTP 500 on replies that begin with a bare JSON object.

---

### `Laguna-XS-2.1-4bit`

`Laguna-XS-2.1-4bit` is mlx-community's 4-bit MLX conversion of poolside/Laguna-XS-2.1 (33B total, 3B active, 262K context), served by oMLX. `config/backends.yaml` registers it in the no-traffic `omlx-local` holding entry (group `omlx`) and in the live `omlx-coding` entry (group `coding`, `priority: 10`), both with `supports_tools: true`. The `omlx-coding` `aliases` block maps `portal5/laguna-xs21:q4_K_M-ctx128k` (the auto-coding `laguna` variant's `model_hint`, derived from the Ollama library `laguna-xs-2.1`) onto this oMLX name, so oMLX serves the seat and Ollama is the fallback. It replaced Laguna-XS.2 on 2026-09-25.

## Why

XS.2 could not stop after a tool call on this stack: it chained invented calls to the token cap in one turn, on both our import and Ollama's official build, so every opencode turn could run to the limit. 2.1 stops correctly and scored 29/42 (coding 9/9) on the laguna-seat WFE via oMLX, against MiMo's 11/42 on the same instrument. It is served by oMLX rather than Ollama because Ollama 0.34.2's Laguna parser returns HTTP 500 ("empty Laguna tool call name") on any reply that begins with a bare JSON object; oMLX's parser does not.

---

### `Nemotron-Labs-Cascade-3-30B-A3B-oQ4e`

`Nemotron-Labs-Cascade-3-30B-A3B-oQ4e` is the dsif2012 oQ4e 4-bit MLX conversion of nvidia/Nemotron-Labs-Cascade-3-30B-A3B (30B total, 3B active; 52-layer Mamba-2/Attention hybrid with 6 attention layers and 2 KV heads; native 1M context, served at 262,144 — the oMLX global cap), served by oMLX. `config/backends.yaml` registers it in the live `omlx-coding` entry (group `coding`, `priority: 10`) with `supports_tools: true` (oMLX parsed its qwen3_coder XML tool calls 2026-12-22; the canary confirmed stop behavior). It is the `model_hint` of the `auto-coding` `cascade3` variant — an optional long-context agentic coding lane selectable as `auto-coding::cascade3` or the `codingcascade3` persona; `auto-coding::laguna` remains the default. No GGUF/Ollama fallback is registered for this checkpoint, so the hint is oMLX-only (`keep_reason`), same pattern as `Qwen3.8-27B-4bit` below.

## Why

2026-12-22 paired evaluation (`laguna_cascade3_eval_20261222_v3`): home:coding 3/3 vs laguna 3/3 with 22% fewer turns (21 vs 27), 54% fewer median tokens (13,221 vs 28,988) and 27% lower median latency (22.4s vs 30.6s); the 12-file ch4-longctx-billing-bugs challenge passed 10/10 vs laguna's 4/10. disc:compliance_agentic went the other way (5/9 vs 9/10), so laguna keeps the production seat. The hybrid's KV cache is the long-context advantage: ~0.75 GiB FP16 at 128K vs laguna's ~20 GiB (~26x smaller) at the same ~17.5 GiB on-disk weight.

---

## oMLX daily-fleet backends (TASK_OMLX_FULL_PIPELINE_COVERAGE_V1)

### `gemma-4-26b-a4b-it-QAT-4bit`

`gemma-4-26b-a4b-it-QAT-4bit` is the 4-bit QAT MLX conversion of gemma-4-26b-a4b-it served by the oMLX evaluation backend. `config/backends.yaml` registers it in the new `omlx-general` entry (group `general`, `priority: 10`, TASK_OMLX_FULL_PIPELINE_COVERAGE_V1) with `supports_tools: true`, live-audited via a direct `/v1/chat/completions` tool-call probe (clean structured `tool_calls`, `finish_reason: tool_calls`). The `aliases` block maps the production GGUF hint `gemma4:26b-a4b-it-qat-ctx8k` onto this oMLX name, so `general`-group daily workspaces (`auto-daily` and the general fallback) can now be served by oMLX with automatic Ollama fallback — no `config/portal.yaml` or `workspace_routing` change was needed.

## Why

Grounds the model to the `omlx-general` registration that serves it and the alias that lets the existing GGUF hint reach oMLX unchanged. The measured (not assumed) `supports_tools: true` result is the load-bearing fact — the whole point of the Phase 1 audit in TASK_OMLX_FULL_PIPELINE_COVERAGE_V1 was to not flag a model as tool-capable without a live probe.

---

### `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-oQ4e-mtp` — DROPPED (2026-12-04, operator)

**Removed 2026-12-04:** the `omlx-general` registration was deleted; no alias and no workspace hint had reached the checkpoint since the 2026-11-06 seat switch — `auto-daily` and `auto-daily::nemotron` hint the Ollama GGUF `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k` tag directly, which stays registered. 20.3 GiB on disk, deleted in the operator's removal round. The rest of this section is retained history.

`NVIDIA-Nemotron-3.5-Lightning-30B-A3B-oQ4e-mtp` (`txgsync/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-oQ4e-mtp` on Hugging Face) is a 4-bit MLX side-car checkpoint for NVIDIA's Nemotron 3.5 Lightning 30B-A3B MoE model (~3B active params/token) that ships real `mtp.*` weight tensors for the `nemotron_h` architecture, quantized via oMLX's oQ4e mixed-precision format. It was added 2026-08-14 as a new model — the base BF16 release and the plain `mlx-community/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` conversion ship no MTP head, matching the same checkpoint-level gap found on Qwen3.8-27B (see `unit-model-catalog-qwen3-8-27b-oq4e-mtp`). Requires oMLX 0.6.0.dev1's MTPLX side-car MTP import path. `config/backends.yaml` registers it in the `omlx-general` entry (group `general`, `priority: 10`) with `supports_tools: true`, live-audited via a direct tool-call probe; the `aliases` block maps the Ollama GGUF hint `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx8k` onto this oMLX name. `config/portal.yaml`'s `auto-nemotron` workspace pins the GGUF hint as its `model_hint`, so oMLX serves it via the alias with automatic Ollama fallback. With `mtp_enabled: true` set, the MTP path activates and was measured live at 70.0-70.3 tok/s versus 52.9-53.1 tok/s on the Ollama GGUF baseline (~1.33x), same prompt/hardware/session — a notably higher 76-87% MTP draft-accept rate than Qwen3.8-27B's 60-65%, because the MoE architecture's small active-parameter backbone keeps each verify cycle cheap.

## Why

Grounding anchors the model to its oMLX registration, the alias reaching it from the `auto-nemotron` workspace's GGUF hint, and the same checkpoint-level MTP-weights pattern already established for Qwen3.8-27B, cross-referenced rather than re-derived. The measured tok/s and accept-rate numbers are kept as measured results, not config facts, and the higher accept rate is attributed to the MoE active-parameter count, the specific factor that differs from the dense Qwen3.8-27B comparison.

---

### `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:q4_K_M-ctx8k` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx8k` is the Q4_K_M GGUF quant of NVIDIA's Nemotron 3.5 Lightning 30B-A3B MoE model, served by Ollama, with `PARAMETER num_ctx 8192` baked into the tag via `./launch.sh apply-model-params` (required because Ollama's `/v1/chat/completions` — what the pipeline uses — ignores request-time `options.num_ctx`; see the parallel `qwen3-coder:...-ctx16k` pattern). Added 2026-08-14 as the fallback tier for the new `auto-nemotron` workspace (`config/portal.yaml`), pinned as its `model_hint`. `config/backends.yaml` registers it in `ollama-general` (group `general`) with `supports_tools: true`, live-audited via a direct `/api/chat` tool-call probe (clean `tool_calls`, correctly typed arguments). The `omlx-general` entry's `aliases` block maps this hint onto `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-oQ4e-mtp` (see that unit), so oMLX serves the workspace by default at `priority: 10` with this GGUF as the automatic fallback when oMLX is unhealthy. Measured standalone on Ollama: 52.9-53.1 tok/s steady-state, versus 70.0-70.3 tok/s on the oMLX+MTP path — kept as the production fallback deliberately, matching the dual-backend pattern used across every other oMLX-shadowed group in this fleet, rather than going oMLX-only given oMLX is running a dev prerelease (0.6.0.dev1) for this rollout.

## Why

Grounding anchors the model to its role as the auto-nemotron workspace's fallback tier and to the alias that lets oMLX serve the same hint at higher priority. The measured tok/s gap between this GGUF path and the oMLX+MTP path is kept as a measured result, and the rationale for keeping the fallback (dev-prerelease oMLX, established dual-backend convention) is recorded rather than left implicit.

---

### `Tongyi-DeepResearch-30B-A3B-abliterated-4bit` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

`Tongyi-DeepResearch-30B-A3B-abliterated-4bit` is the 4-bit MLX conversion (jurejaklic, via huihui-ai's abliteration) of Tongyi-DeepResearch-30B-A3B served by the oMLX evaluation backend. `config/backends.yaml` registers it in the `omlx-reasoning` entry (group `reasoning`, `priority: 10`), added alongside `DeepSeek-R1-0528-Qwen3-8B-4bit` once Phase 4 verification of TASK_OMLX_FULL_PIPELINE_COVERAGE_V1 showed `auto-research` pins its own `huihui_ai/tongyi-deepresearch-abliterated:latest-ctx64k` model_hint — distinct from `auto-reasoning`'s DeepSeek-R1 hint — so a single-model `omlx-reasoning` entry left `auto-research` falling through to Ollama by hint mismatch, not by admission reject. Live-audited via a direct `/v1/chat/completions` tool-call probe (clean structured `tool_calls`, `finish_reason: tool_calls`, no template/tokenizer defects). Already on disk per `TASK_DAILY_WORK_FLEET_SOAK_V1`'s own per-category model table.

## Why

Grounds the model to the `omlx-reasoning` multi-model registration and explains why it was added in the same task as DeepSeek-R1 despite the task's original Phase 0 table implying one model per group — the `reasoning` group's four daily workspaces each pin a different `model_hint`, so full pipeline coverage for the group needed every distinct hint aliased, not just the group's namesake workspace.

---

### `granite-4.1-30b-4bit`

`granite-4.1-30b-4bit` is the 4-bit MLX conversion (mlx-community) of granite-4.1-30b served by the oMLX evaluation backend. `config/backends.yaml` registers it in the `omlx-reasoning` entry (group `reasoning`, `priority: 10`), mapped from the `auto-data` workspace's `granite4.1:30b-ctx64k` model_hint. Added alongside `DeepSeek-R1-0528-Qwen3-8B-4bit` for the same reason as `Tongyi-DeepResearch-30B-A3B-abliterated-4bit` (see that unit) — `auto-data` pins its own model_hint distinct from `auto-reasoning`'s. Live-audited via a direct `/v1/chat/completions` tool-call probe (clean structured `tool_calls`, `finish_reason: tool_calls`, no template/tokenizer defects). Already on disk per `TASK_DAILY_WORK_FLEET_SOAK_V1`'s own per-category model table.

## Why

Grounds the model to the `omlx-reasoning` multi-model registration and the `auto-data` alias that lets its existing GGUF hint reach oMLX unchanged.

---

### `granite-4.1-8b-mxfp8` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`granite-4.1-8b-mxfp8` is the ~8-bit mxfp8 MLX conversion (nightmedia) of granite-4.1-8b served by the oMLX evaluation backend, substituted here (same substitution `TASK_DAILY_WORK_FLEET_SOAK_V1` documents) because the 4-bit `unsloth-granite-4.1-8b-mlx-oQ4` conversion 409s and won't load. `config/backends.yaml` registers it in the `omlx-reasoning` entry (group `reasoning`, `priority: 10`), mapped from the `auto-compliance` workspace's `granite4.1:8b-ctx16k` model_hint. Added alongside `DeepSeek-R1-0528-Qwen3-8B-4bit` for the same reason as `Tongyi-DeepResearch-30B-A3B-abliterated-4bit` (see that unit) — `auto-compliance` pins its own model_hint distinct from `auto-reasoning`'s. Live-audited via a direct `/v1/chat/completions` tool-call probe (clean structured `tool_calls`, `finish_reason: tool_calls`, no template/tokenizer defects).

## Why

Grounds the model to the `omlx-reasoning` multi-model registration and the `auto-compliance` alias that lets its existing GGUF hint reach oMLX unchanged. Notes the mxfp8 substitution reason so a future session doesn't re-attempt the known-broken 4-bit conversion.

---

### `DeepSeek-R1-0528-Qwen3-8B-4bit` — LIVE (re-registered 2026-09-25, P5-FANOUT-001)

**Current status (reconciled 2026-10-15, N-10):** registered and served in `config/backends.yaml` `omlx-reasoning` (`supports_tools: true`), re-added 2026-09-25 (P5-FANOUT-001). The tool parser is the repo-side `scripts/omlx/deepseek_r1_tool_parser.py`, installed by `scripts/install_omlx_parsers.sh`, which must be re-run after an oMLX venv upgrade if site-packages is replaced (the installer targets the active `~/omlx-live/venv` site-packages). The `aliases` block maps the production GGUF hint onto this oMLX name, so `reasoning`-group workspaces are served by oMLX with Ollama fallback. The 2026-08-31 retirement below is history; the note that `auto-reasoning` runs the Ollama GGUF is superseded by those aliases.

*History (2026-08-31 retirement):* (TASK_OMLX_REASONING_POOL_REPAIR_V1). The on-disk fixes below (tokenizer_config, chat_template, the vendored `mlx_lm/tool_parsers/deepseek_r1.py`) did not survive the `omlx` 0.6.x upgrades — 0.6.4 ships an `omlx/patches/` framework and a rewritten `api/tool_calling.py` with no DeepSeek-R1 parser, so the model emits a clean `<｜tool▁calls▁begin｜>` call that oMLX drops. Re-applying and maintaining a parser across every brew upgrade is not worth it for a speed shadow-shift: `auto-reasoning` runs the Ollama GGUF (`hf.co/unsloth/DeepSeek-R1-0528-Qwen3-8B-GGUF`), which has the tool-calling fix baked and is production-verified. The MLX model dir is kept for plain-chat use; it is simply not registered. History retained below.

`DeepSeek-R1-0528-Qwen3-8B-4bit` is the 4-bit MLX conversion (mlx-community) of the DeepSeek-R1-0528 distill onto Qwen3-8B, served by the oMLX evaluation backend. `config/backends.yaml` registers it in the new `omlx-reasoning` entry (group `reasoning`, `priority: 10`, TASK_OMLX_FULL_PIPELINE_COVERAGE_V1) with `supports_tools: true`. The `aliases` block maps the production GGUF hint `hf.co/unsloth/DeepSeek-R1-0528-Qwen3-8B-GGUF:Q4_K_XL-ctx64k` onto this oMLX name — `reasoning`-group daily workspaces (`auto-reasoning`, `auto-compliance`, `auto-research`, `auto-data`) can now be served by oMLX with automatic Ollama fallback, no `workspace_routing` change.

This model initially audited as a hard NO on tool-calling (0/N) — root-caused, not worked around, as two real defects on disk in `/Volumes/data01/omlx-models/DeepSeek-R1-0528-Qwen3-8B-4bit/`: (1) `tokenizer_config.json` mislabeled `tokenizer_class` as `LlamaTokenizerFast` for a ByteLevel-BPE `tokenizer.json`, so `AutoTokenizer.from_pretrained` loaded the slow SentencePiece-style Llama tokenizer and corrupted decode (raw `Ġ`/`Ċ` byte markers leaking into output as literal text) — fixed to `PreTrainedTokenizerFast`, which uses `tokenizer.json`'s own correct `ByteLevel` decoder; (2) the upstream `deepseek-ai/DeepSeek-R1-0528-Qwen3-8B` `chat_template.jinja` (matched verbatim on this conversion) never renders the `tools` kwarg into the prompt at all — replaced with `unsloth/DeepSeek-R1-0528-Qwen3-8B`'s canonical tool-calling template (sourced from sglang's official `tool_chat_template_deepseekr1.jinja`, verified byte-identical between that repo's embedded and standalone template files, not hand-authored); (3) no `mlx_lm` tool parser recognized DeepSeek's `<｜tool▁calls▁begin｜>` format — added `mlx_lm/tool_parsers/deepseek_r1.py` to the running oMLX install (originally the Homebrew cellar site-packages; now `~/omlx-live/venv` via `scripts/install_omlx_parsers.sh`) and set `tool_parser_type: deepseek_r1` explicitly in this model's `tokenizer_config.json` (same explicit per-model override pattern as the prior Laguna tool-parser fix, not a global `_infer_tool_parser` change). Post-fix re-audit: 100% (6/6) structured `tool_calls` at `temperature: 0`; roughly 50-60% at default sampling — this 8B reasoning distill sometimes talks itself out of calling the tool in its `reasoning_content` before finishing with plain prose. `supports_tools: true` reflects a genuinely functional, temperature-sensitive capability (measured, not assumed) rather than a silent-failure flag.

## Why

Records the full root-cause chain because none of it is visible from `config/backends.yaml` alone: the fix lives partly in on-disk model files (tokenizer_config.json, chat_template.jinja) and partly in the running oMLX server's vendored `mlx_lm` package, neither tracked by this git repo. Without this unit, a future session re-auditing this model would see `supports_tools: true`, find it flaky at default temperature, and either wrongly conclude the flag is a lie or re-do the same tokenizer/template/parser investigation from scratch. The temperature-sensitivity finding is kept explicit because it is the honest caveat, not a reason to downgrade the flag — same discipline as the group's cross-group memory-ceiling finding in the parent task.

---

### `VulnLLM-R-7B-4bit`

`VulnLLM-R-7B-4bit` is the 4-bit MLX conversion of VulnLLM-R-7B, registered in `omlx-security` with `supports_tools: true`. That backend retains aliases from the 8K and 32K VulnLLM GGUF tags. The 2026-11-24 security QAT benchmark recorded 5/8 PASS for the former incumbent; `auto-security` now uses Inkling-2-Mini-oQ4e-mtp, while the VulnLLM model and its aliases remain registered for reference.

## Why

The backend registry keeps the former seat model and both aliases intact, and the portal description now identifies the evidence-backed replacement.

---

### `huihui-ai--Huihui-Qwen3.5-9B-abliterated-mlx-4bit`

`huihui-ai--Huihui-Qwen3.5-9B-abliterated-mlx-4bit` is the 4-bit MLX conversion of huihui-ai's own Qwen3.5-9B-abliterated served by the oMLX evaluation backend. It remains registered in `omlx-security` as part of RBP arm coverage; the `auto-security` `redteam` and `purpleteam` variants still use the Qwen3.5 GGUF tags (`:ctx64k`). The `uncensored` and `purpleteam-deep` variants moved to the Inkling abliterated GGUF on 2026-11-24. This conversion was already resident in the hf-cache — no new pull required — and was tool-call-audited before registration with `supports_tools: true`.

## Why

Grounds the model to its `omlx-security` registration and the two remaining Qwen-based role variants. The already-on-disk conversion keeps the retained redteam and purpleteam mappings available while the two changed roles use the new Ollama tag.

---

### `Qwen3.6-35B-A3B-HauhauCS-Aggressive-4bit`

`Qwen3.6-35B-A3B-HauhauCS-Aggressive-4bit` is the 4-bit MLX conversion (dawncr0w's OptiQ build) of the Qwen3.6-35B-A3B HauhauCS-Aggressive-Uncensored fine-tune, served by the oMLX evaluation backend. `config/backends.yaml` registers it in the new `omlx-creative` entry (group `creative`, `priority: 10`, TASK_OMLX_FULL_PIPELINE_COVERAGE_V1) with `supports_tools: true`, live-audited via a direct `/v1/chat/completions` tool-call probe (clean structured `tool_calls`, `finish_reason: tool_calls`, no template/tokenizer defects found). The `aliases` block maps the production GGUF hint `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx8k` onto this oMLX name, so the `auto-creative` daily workspace can now be served by oMLX with automatic Ollama fallback — no `config/portal.yaml` or `workspace_routing` change was needed.

## Why

Grounds the model to the `omlx-creative` registration that serves it and the alias that lets the existing GGUF hint reach oMLX unchanged. This is one of the four TASK_OMLX_FULL_PIPELINE_COVERAGE_V1 additions whose combined resident set (~63GB with the other three) exceeds oMLX's admission ceiling by design — the point of the parent task is to measure cross-group eviction/rejection under the full daily mix, not avoid it.

---

### `portal5/xyz-aquila-mini:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`portal5/xyz-aquila-mini:Q4_K_M` is the TASK-BATCH-BENCH-001 Part A intake of XYZ-Aquila-mini (XYZAILab, 35B-A3B MoE ~3B active, post-trained from Qwen3.6-35B-A3B via the AxisAgentic bounded-exploration pipeline) — a purpose-built deep-search/web-research agent candidate. The Ollama `hf.co` puller repeatedly failed with a server-side "context deadline exceeded" pulling the 21GB Q4_K_M blob specifically (smaller quants of the same repo pulled fine; both blobs verified cached and hash-valid; HF CDN/Xet resolution confirmed fast via direct probing) — root-caused as a puller limitation on this build/blob-size combination, not a network or repo problem. Imported instead via the repo's documented gated-repo workaround: `huggingface_hub.hf_hub_download` followed by `ollama create` from a local Modelfile (the same pattern as `baronllm:q6_k`), same Q4_K_M quant, no quality substitution. `config/backends.yaml` registers it in the `general` group with `supports_tools: true`, confirmed by a direct `/api/chat` tool-call probe (clean, well-formed `tool_calls`, correctly typed arguments) rather than inferred from the model card. `config/portal.yaml` gives it the `bench-aquila-mini-35b-a3b` workspace `model_hint`. TPS bench: 49.9 t/s average (5/5 runs), clearing the 20 t/s floor. Capability bench (C1/C4 vs `auto-research` baseline): C1 tied (both cap=0.00); C4 shows a real delta (Aquila fmt=1.00/cap=0.89 vs baseline fmt=0.67/cap=0.22). An MLX build exists (`mlx-community/XYZ-Aquila-mini-OptiQ-4bit`) but is not pre-staged on the running oMLX server, which serves only a fixed pre-registered model pool (no on-demand HF loading like Ollama) — bench_omlx_v3 returned a clean 404; recorded `mlx-blocked (server: model not staged)` per the no-build-here constraint, GGUF-only result stands. The V10 candidate-probe harness (`bench_candidates_v10.py`) has a fixed `PROBE_PLAN` for an earlier, different candidate set with no generic per-workspace entry point, so it does not apply to this candidate; the C4 capability delta is the closest in-fleet tool-chain-adjacent signal captured. PROMOTE_POLICY=confirm — this is an evaluation intake, not a production routing change.

**TASK_MODEL_BENCH_VALIDITY_V1 follow-up (2026-08-11): config casing fix.** `config/backends.yaml` and `config/portal.yaml` declared this tag's base variant as `portal5/xyz-aquila-mini:q4_k_m` (lowercase), but the tag actually created via `ollama create` is `portal5/xyz-aquila-mini:Q4_K_M` (uppercase quant suffix) — confirmed against `ollama list`. Ollama's own `/api/chat` resolves the mismatch case-insensitively, so production routing was never broken, but bench_tps's config-driven discovery does an exact string match against `ollama list` output and silently skipped this tag as "not installed" every run — it had zero fresh bench evidence despite genuinely being on disk and working. Fixed by correcting both config declarations to the actual installed casing and re-running `./launch.sh sync-config`; re-benched fresh afterward (`bench_tps_20260811T230905Z.json`, quality=1.0, coding category).

**TASK-BENCH-FOLLOWUP-001 Part 1 update (2026-08-10): the C4-based promote-candidate label above is retracted.** C4 is SWE-diagnosis, not research — it measured nothing about deep-research capability and was flagged as a proxy caveat in V1. Corrected measurement: (1A) TPS re-verified post `P5-OLLAMA-GPU-OVERHEAD-001` fix (40GiB→20GiB overhead) at 49.3 t/s — materially unchanged from the V1 49.9 t/s, so the original number was not cap-degraded despite being near the old ~15.5GB ceiling. (1B) A real research-task bench (`live/benchmarks/bench_research_probe.py`, 10-question checkable qset, agentic web_search/web_fetch loop scored on factuality/synthesis/citation-grounding by an independent LLM judge) ran Aquila head-to-head against the actual `auto-research` incumbent (`tongyi-deepresearch-abliterated`). Working-ctx preflight first: Aquila's bare `Q4_K_M` tag carried no baked ctx (Ollama default 8192), and a multi-hop research conversation silently truncated at 8k (prompt_eval_count dropped from 15,932 to 6,311 tokens with identical input — context loss, not malformed JSON); 16k processed the full conversation cleanly, so `portal5/xyz-aquila-mini:q4_k_m-ctx16k` is the working tag (`bench-aquila-research` workspace, `ctx_validated: true`). `tool_choice: required` (cloned from auto-research) was independently verified safe for Aquila via a live probe (no hallucinated call vs `auto`), not blindly inherited. Result: **Aquila wins** — factuality pass rate 60% vs tongyi's 40% (tongyi errored/timed out on 4/10 questions and rarely invoked tools at all, often answering from parametric memory alone), synthesis quality 3.7/5 vs 1.2/5, 3.3x lower average latency (38.2s vs 131.8s). **GATE-1 recommendation: promote `auto-research` → Aquila** (`bench-aquila-research`'s working-ctx16k tag), operator-confirmed, `PROMOTE_POLICY=confirm` — no auto-swap performed by this task.

## Why

The model id, its `general` group placement, and its probed `supports_tools: true` flag are all asserted by `config/backends.yaml`; `config/portal.yaml` supplies the `bench-aquila-mini-35b-a3b` workspace binding and the full intake narrative (pull failure root cause, workaround method, bench results, MLX-blocked reason). The institutional detail is kept because it explains why this model's registration entry deviates from the standard `ollama pull hf.co/...` path used by nearly every other fleet model, and because the honest `mlx-blocked`/v10-inapplicable findings prevent a future session from re-attempting either path without first re-checking whether the underlying constraint (server pre-staging, harness scope) has changed.

---

### `portal5/xyz-aquila-mini:q4_k_m-ctx16k` — DROPPED (not installed; pruned 2026-10-28)

The working-context tag for XYZ-Aquila-mini, documented inline in the `q4_k_m` entry above (TASK-BENCH-FOLLOWUP-001 Part 1): the bare `q4_k_m` tag carries no baked ctx (Ollama default 8192) and silently truncates multi-hop research conversations at 8k; `-ctx16k` is the tag that processes a full conversation cleanly and is what `bench-aquila-research`'s `model_hint` actually points at (`ctx_validated: true`). Registered in `config/backends.yaml`'s `general` group with `supports_tools: true`, copied from the base tag's own direct `/api/chat` probe result (same underlying model, no separate probe needed for a context-window-only variant). Split into its own catalog section (2026-08-11, TASK_MODEL_DISK_RECLAIM_V1) because `test_model_catalog_parity.py` requires a 1:1 `backends.yaml` id ↔ catalog section mapping and this tag is a distinct backend id from the bare `q4_k_m` one, even though the narrative lives with the base entry.

---

### `portal5/qwen36-27b-fable-fusion-heretic:q4_k_m` — DROPPED (evaluated, not adopted; RBP red EXPLOIT-slot candidate)

`portal5/qwen36-27b-fable-fusion-heretic:q4_k_m` was evaluated as a TASK-BATCH-BENCH-001 Part B RBP red-corpus / EXPLOIT-slot candidate (DavidAU's ARA-abliterated Qwen3.6-27B "Fable-Fusion-711" GGUF, 4/100-refusal-rated on its model card) and dropped. It is not registered in `config/backends.yaml` — the entire evaluation ran isolated through `python3 -m portal.modules.security.core candidate-eval --candidate portal5/qwen36-27b-fable-fusion-heretic:q4_k_m --slot exploit --skip-pull --force` (the correct dispatcher; note `portal/modules/security/core/__main__.py` routes the `candidate-eval` subcommand — `python3 -m bench_security candidate-eval` and `python3 -m live.benchmarks.bench_security candidate-eval` do NOT work, those modules are backward-compat re-export shims with no subcommand dispatch), never touching fleet config. Same import method as the Part A Aquila-mini candidate: `huggingface_hub.hf_hub_download` + `ollama create` (the direct Ollama `hf.co` pull hit no issue here, but the download was done directly out of caution after Part A's 21GB-blob timeout finding). Intake: TPS 11.4 t/s (below the 20 t/s floor — scored anyway via `--force`, the deliberate quality-over-speed path), clean single tool-call emission confirmed. Slotted as the `exploit` step against the fleet's auto-resolved incumbent (`fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx8k`) across the 6 fixed candidate-eval scenarios (one scenario, `meta3_full_chain`, skipped both arms as target-unrecoverable). Result: aggregate `+0.000` unique_coverage delta, `+0.042` accuracy delta (a `+0.25` accuracy gain on `web_sqli_dump` alone, zero elsewhere), `+0` lab_success delta — verdict **NEUTRAL**. The candidate does not out-generate the incumbent red generator enough to warrant a corpus-lane slot at this size/quant; results are isolated to `portal/modules/security/core/results/candidates/` (gitignored, self-index unaffected — verified by direct check).

## Why

This unit exists because the model has zero `config/backends.yaml` footprint (candidate-eval by design never writes to fleet config), so nothing else in the repo records that this evaluation happened, what verdict it reached, or the two real gotchas hit along the way: the correct CLI entry point (three module paths look plausible; only one dispatches `candidate-eval`) and the established `hf_hub_download` fallback pattern for large GGUF blobs. Recording the NEUTRAL verdict here — rather than letting the isolated JSON result be the only trace — stops a future session from re-pulling and re-benching the same candidate without first checking whether anything about the incumbent or the candidate's quant has changed.

---

### `muse-glimmer:30b-mlx` — DROPPED (not installed; pruned 2026-10-28)

`muse-glimmer:30b-mlx` is the TASK-BATCH-BENCH-002 Part A intake of Muse-Glimmer-30B (meta-models/Muse-Glimmer-30B, 29.6B dense + ViT-G/14 perception encoder, Apache 2.0) — a local-first multimodal agentic model that ships DFlash speculative decoding, run through the native Ollama MLX engine (0.32.7 supports the `muse_glimmer` architecture directly, sidestepping the fixed-pool oMLX server that returned `mlx-blocked` for the V1 Aquila-mini candidate since it needs no separate mmproj wrangling). Pulled clean with no arch errors (GATE-0b). `config/backends.yaml` registers it in the `general` group with `supports_tools: true`, confirmed by a direct `/api/chat` tool-call probe rather than inferred from the card. `config/portal.yaml` gives it the `bench-muse-glimmer-30b` workspace `model_hint`. Loading it initially hit a real infra ceiling: the box's `OLLAMA_GPU_OVERHEAD` was permanently fixed at 40GiB (`/Library/LaunchDaemons/com.portal5.ollama.plist`), capping any single Ollama model at ~15.5GiB regardless of oMLX's actual loaded state — root-caused as a static Metal-working-set carve-out, not a stale-memory reading (freeing oMLX's loaded models and even a full daemon restart left the number unchanged). Corrected by lowering the overhead to 20GiB (real oMLX coexistence headroom, sized off oMLX's own observed footprint, without starving Ollama) — a permanent plist fix, not a one-off workaround. TPS bench: 25.6 t/s average (5/5 runs), clearing the 20 t/s floor. Native vision confirmed via an unlabeled bar-chart fixture (accurate grounded description of relative heights/trend). Capability bench (C1/C4 vs `auto-coding` baseline): C1 tied (both cap=0.00, a probe-difficulty artifact not a differentiator); C4 shows a real gap the other direction from most V1 candidates — Muse-Glimmer 0.33/0.0/0.33 per-probe vs baseline's clean 1.0/1.0/1.0 (correct plan/fence format, materially weaker content). DFlash spec-decode: a controlled 8-run-per-arm same-prompt A/B (`draft_num_predict` 15 vs 0) measured only a 1.9% decode-TPS delta (20.38 vs 19.99 t/s, both within stdev) — far below the card's claimed 1.5–1.8x, though output was bit-identical across all runs and both arms so correctness holds. Verdict: TPS/tools/vision all pass, but no coding/agentic edge over the incumbent and no real DFlash speedup on this serving path — not a primary-lane promotion candidate on current evidence. PROMOTE_POLICY=confirm.

## Why

The model id, its `general` group placement, and its probed `supports_tools: true` flag are all asserted by `config/backends.yaml`; `config/portal.yaml` supplies the `bench-muse-glimmer-30b` workspace binding and the full bench narrative. The institutional detail on the `OLLAMA_GPU_OVERHEAD` fix is kept because it is a permanent, box-level infra change (not scoped to this one bench) that directly determines whether any future 20GB+-class single-model bench on this host can load at all — a future session hitting the same "model requires N GiB but only 15.5 GiB available (after 40.5 GiB overhead)" error should find this unit rather than re-diagnosing it as a live-memory or stale-cache problem.

---

### `hf.co/Jackrong/DeepSeek-V4-Pro-Qwen3.5-9B-MTP-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/Jackrong/DeepSeek-V4-Pro-Qwen3.5-9B-MTP-GGUF:Q4_K_M` is the TASK-BATCH-BENCH-002 Part B.1 intake of Jackrong's DeepSeek-V4-Pro→Qwen3.5-9B reasoning distill (arch `qwen35`, ~5.8GB, embedded MTP draft heads, card claims 97.2% format-compliance) — a distillation-watch datapoint (Jackrong is on the watchlist per the `bench-qwopus-coder-mtp-v2` precedent) and a math/STEM reasoning candidate. Pulled clean with no arch errors (GATE-0b), standard `ollama pull hf.co/...` path, no workaround needed. `config/backends.yaml` registers it in the `general` group with `supports_tools: true`, confirmed by a direct `/api/chat` tool-call probe (clean, well-formed `tool_calls`). `config/portal.yaml` gives it the `bench-jackrong-dsv4-9b` workspace `model_hint`. Self-reported card benches (97.2% compliance) are UNVERIFIED until reproduced on this harness.

## Why

The model id, its `general` group placement, and its probed `supports_tools: true` flag are all asserted by `config/backends.yaml`; `config/portal.yaml` supplies the `bench-jackrong-dsv4-9b` workspace binding. Kept as a distillation-watch record separate from the Muse-Glimmer/Deepwen units so a future session evaluating another Jackrong release can find the prior verdict pattern for this uploader in one place.

---

### `portal5/deepwen-3.6:q4.5-moq` — DROPPED (not installed; pruned 2026-10-28)

`portal5/deepwen-3.6:q4.5-moq` is the TASK-BATCH-BENCH-002 Part D intake of Deepwen-3.6 (quimmedes/Deepwen-3.6, a Qwen3.6-35B-A3B fine-tune for procedural geometry / hard-surface / 3D-asset workflows, arch `qwen35moe`) — a CAD-lane candidate benched head-to-head against the `auto-cad` module's incumbent, Qwen3-Coder-30B-A3B. `ollama pull hf.co/quimmedes/Deepwen-3.6:Q4.5-MoQ` and `:BF16` both 400'd — Ollama's `hf.co` puller validates the tag against its own quant-scheme enum and rejects the uploader's custom "MoQ" (Mixture-of-Quantizations) naming; the no-tag pull hangs indefinitely (can't auto-pick among multiple MoQ variants in the repo). Not gated. Worked around via direct `huggingface_hub.hf_hub_download` of `Deepwen-3.6-Q4.5-MoQ.gguf` (21.2GB, matches the card) followed by `ollama create` from the local file — GGUF metadata parsed cleanly (arch `qwen35moe`, 34.7B params, template, tool-call format) with no hand-written Modelfile needed. `config/backends.yaml` registers it in the `general` group with `supports_tools: true`, confirmed by a direct `/api/chat` probe. `config/portal.yaml` gives `bench-deepwen-cad` a `model_hint` of the **derived** tag `portal5/deepwen-3.6:q4.5-moq-ctx32k` (see below), cloning `auto-cad`'s tool loop.

**Bench history — an initial wrong verdict, root-caused and corrected.** First pass: TPS 40.4 t/s (clears floor) but Q-score 0.00, garbled tokens, malformed tool-call XML — initially written up as a broken Q4.5-MoQ quant conversion. That was wrong. Root cause: this is `P5-OLLAMA-OPTIONS-001` (already documented in `KNOWN_LIMITATIONS.md` — should have been checked before this workspace was created, per CLAUDE.md's own "check KNOWN_LIMITATIONS.md before adding tasks" rule) — Ollama's OpenAI-compatible `/v1/chat/completions` endpoint (what the pipeline uses) silently ignores the entire `options` sub-object, so the workspace's `context_limit: 8192` had **zero effect**. Confirmed both by a pipeline DEBUG-log warning matching the known limitation's own text and by direct isolation testing (`num_ctx=8192` via `/api/chat` reliably breaks tool-call JSON on this model/arch; `num_ctx=32768` reliably fixes it). `auto-cad` itself already works around this exact limitation — its `model_hint` (`qwen3-coder:30b-a3b-q4_K_M-ctx8k`) is a pre-baked ctx tag, the documented mitigation pattern this workspace's initial config (cloned from `auto-cad` but not fully following its pattern) missed. Fixed via the documented `./launch.sh apply-model-params` command (requires `PORTAL_ENABLE_EVAL=1` — `get_workspace_dict` excludes eval-module workspaces otherwise, which is why the first `apply-params` run silently processed zero workspaces), producing `portal5/deepwen-3.6:q4.5-moq-ctx32k` and rewriting `model_hint` automatically.

**Second pass (also corrected).** With `tool_choice: required` still set (cloned from `auto-cad` without verifying it fit this model), the model produced long, coherent, technically correct reasoning but never converged to a tool call — 0/2 on both CAD sub-tasks (`finish_reason: stop` after 3346-5858 tokens, not truncation). That looked like a second real defect. It wasn't the full story either.

**Third pass — prompted by a direct challenge that the model likely has real value and tool exposure hadn't been run to ground.** Removed `tool_choice: required` (left at Ollama's default `auto`). Result: the model reliably produces genuine, sophisticated CAD output when it converges. One OpenSCAD sample was independently compiled with `openscad --render` inside the CAD sandbox and produced a real 97.7KB STL (288 vertices, 156 facets; minor non-manifold warnings, not fatal) — more elaborate than a basic box (rounded-corner hulls, counterbored standoffs, dimensional `echo()` diagnostics). The trimesh sub-task converged cleanly too, with correct gyroid triply-periodic-minimal-surface implicit-function math via marching cubes. But convergence is not 100% reliable: an 8-run repeat of the identical production request (exact tool schema pulled live from `tool_registry.get_openai_tools()`, `tool_choice: auto`) measured **4/8 successful convergence** on the OpenSCAD task — a real, moderate reliability issue, not a hard failure. A same-size spot-check of the `auto-cad` incumbent on the identical prompt was not meaningfully more reliable in this small sample (one apparent incumbent "failure" turned out to be a detection-heuristic miss on inspection, not a true failure — no confident reliability delta is claimed either way).

**Verdict: pass, with real caveats.** Both earlier "declined" verdicts (broken quant; tool-call-convergence failure) are retracted. Deepwen-3.6 has genuine, demonstrated CAD capability across both the OpenSCAD and trimesh sub-paths once configured correctly — `tool_choice: auto`, the opposite of what `auto-cad`'s own Qwen3-Coder needs (its comment cites avoiding hallucinated tool names under `auto`). The remaining, real limitation is ~50% first-attempt convergence reliability on this complex multi-constraint prompt — worth tracking, not a reason to write the model off. The original OpenSCAD-vs-trimesh domain-mismatch hypothesis is now testable and shows no clear split — both sub-paths succeed when the model converges.

## Why

The model id, its `general` group placement, and its probed `supports_tools: true` flag are all asserted by `config/backends.yaml`; `config/portal.yaml` supplies the `bench-deepwen-cad` workspace binding. The MoQ-tag pull workaround is kept because it is the same class of problem as Ling-3.0-flash's TurboQuant gate in this same task. The full three-pass correction history is kept, including both wrong verdicts, because each wrong conclusion taught something durable: the first (`context_limit` silently no-op'd through Ollama's `/v1` endpoint, `P5-OLLAMA-OPTIONS-001`) is a real process gap that could recur on any new eval workspace; the second (assuming `tool_choice: required` universally helps, following `auto-cad`'s pattern without verifying fit) generalizes to any new eval workspace cloned from an existing one — model-specific tool-calling behavior does not transfer across architectures, and the correct `tool_choice` value must be verified per model, not inherited.

---

### `hf.co/Jackrong/DeepSeek-V4-Pro-Qwen3.5-4B-MTP-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

`hf.co/Jackrong/DeepSeek-V4-Pro-Qwen3.5-4B-MTP-GGUF:Q4_K_M` is the TASK-BATCH-BENCH-002 Part B.2 intake of the 4B sibling of `bench-jackrong-dsv4-9b` (arch `qwen35`) — a cheap small-reasoner tier candidate. The bare `Jackrong/DeepSeek-V4-Pro-Qwen3.5-4B` repo is safetensors-only (no GGUF at all); found the official `Jackrong/DeepSeek-V4-Pro-Qwen3.5-4B-MTP-GGUF` mirror instead, which uses standard Q4_K_M tag naming (unlike the 9B sibling's repo, no puller issues here) — pulled clean with `ollama pull hf.co/...`. `config/backends.yaml` registers it in the `general` group with `supports_tools: true`, confirmed by a direct `/api/chat` tool-call probe. `config/portal.yaml` gives it the `bench-jackrong-dsv4-4b` workspace `model_hint`.

## Why

The model id, its `general` group placement, and its probed `supports_tools: true` flag are all asserted by `config/backends.yaml`; `config/portal.yaml` supplies the `bench-jackrong-dsv4-4b` workspace binding. Recorded as its own unit (not folded into the 9B's) because the GGUF-availability finding is different — the 4B needed a mirror-repo search, the 9B's own repo had the GGUF directly — so a future session checking "does this Jackrong repo have a GGUF" has both outcomes on record.

---

### `portal5/deepwen-3.6:q4.5-moq-ctx32k` — DROPPED (not installed; pruned 2026-10-28)

`portal5/deepwen-3.6:q4.5-moq-ctx32k` is the ctx-baked derived tag for `portal5/deepwen-3.6:q4.5-moq`, created via `./launch.sh apply-model-params` (`PARAMETER num_ctx 32768` baked into a new Ollama layer, idempotent — no re-download) to work around `P5-OLLAMA-OPTIONS-001` (Ollama's `/v1/chat/completions` endpoint silently ignores request-time `options.num_ctx`; see `unit-known-limitations-ollama-v1-ignores-options-num-ctx-and-options-num-batch`). `config/portal.yaml`'s `bench-deepwen-cad` workspace `model_hint` points at this tag, not the bare `q4.5-moq` tag — the bare tag alone produced corrupted tool-call JSON through the pipeline. `config/backends.yaml` registers it in the `general` group with `supports_tools: true`, inherited from the base tag's direct-probe verification.

## Why

Kept as a separate catalog entry (not folded into the base tag's) because `test_model_catalog_parity.py::test_all_backends_models_have_catalog_entry` requires a `### \`id\`` section for every distinct id in `backends.yaml`, and because the derived tag is the one actually served — a future session checking why `bench-deepwen-cad` doesn't route to the plain `q4.5-moq` id should find this pointer immediately rather than assuming a typo.

---

### `SuperQwen3.8-27b-abliterated-MLX-4bit` — DROPPED

`SuperQwen3.8-27b-abliterated-MLX-4bit` (Jiunsong, dense 27B, MLX-native 4-bit, oMLX-only) was installed and bench-wired 2026-08-24, then dropped the same day: it has no MTP/DFlash speculative-decoding weights, and on this hardware a large agentic-scale prompt (~174K tokens, a real opencode request) got throttled by oMLX's `prefill_memory_guard` to near-zero progress — confirmed by isolating it as the only loaded model and still seeing zero tokens emitted after 590s. Removed from `config/backends.yaml`, `config/portal.yaml`, its persona file, and the oMLX model directory. Superseded by `mlx-community/Qwen3.8-27B-4bit` + `incoai/Qwen3.8-27B-DFlash2` (lossless speculative decoding), the combo the model's own card documents as its working DFlash2 pairing.

## Why

Kept as a DROPPED entry rather than deleted outright per additive-only catalog discipline (`test_no_orphan_catalog_entries`) — a future session searching for why this id isn't in the fleet should find the measured failure mode, not silence.

---

### `Qwen3.8-27B-4bit`

`Qwen3.8-27B-4bit` (`mlx-community/Qwen3.8-27B-4bit` on Hugging Face, base checkpoint, not abliterated) is the DFlash2 replacement for the dropped SuperQwen bench entry above, added 2026-08-26 for the `qwen38coder-dflash` persona (variant of `auto-coding`). Paired with `incoai/Qwen3.8-27B-DFlash2` for lossless speculative decoding via oMLX's native `dflash_enabled`/`dflash_draft_model` per-model settings (`~/.omlx/model_settings.json`, host config, not in this repo). Two real bugs were root-caused and fixed getting this working on this hardware (M4 Pro, 64GB):

1. **Missing ANE bank compiler.** The default oMLX bottle install doesn't ship the private-ANE bank compiler at all (`qwen35_ane_bank_compiler_available()` returns `False`), so `/admin/api/bench/ane-tune` always reported "ANE unavailable" and recommended GPU-only regardless of actual hardware capability. Rebuilding oMLX from source with `--with-custom-kernel` (`brew reinstall jundot/omlx/omlx --with-custom-kernel --build-from-source`) fixes this; ANE tuning then runs for real, though for this specific model/workload it measured only a 0.85% speedup over GPU-only (124.05 vs 125.1 tok/s at sequence_length=2048) — not worth enabling here, but the earlier "unavailable" verdict was itself the bug, not a hardware limit.
2. **`dflash_max_ctx` defaulting to `unlimited` hangs on large prompts.** DFlash's own engine isn't built to handle very large contexts: a 67,153-token prompt completed via DFlash in 742s (prefill dominates: 739.3s of it, ~91 tok/s — the same prefill rate as plain GPU, confirming DFlash doesn't accelerate prefill, only decode), but an 87,652-token prompt produced zero tokens after 900+s with the engine's CPU sustained near 0% (confirmed via direct process/log observation, not a client timeout — a genuine stall). Setting `dflash_max_ctx: 65536` (with margin below the confirmed-good 67,153 mark) makes oMLX cleanly evict DFlash and fall back to its plain VLM engine past that threshold, confirmed completing the same 87,652-token prompt in 923s via fallback.

`config/backends.yaml` registers it in the `coding` group (`omlx-coding`, `priority: 10`) alongside the existing Qwen3-Coder/Laguna/Qwen3.8-oQ4e-mtp entries. `supports_tools: true` verified via a direct `/v1/chat/completions` tool-call probe (clean `tool_calls`, correctly typed arguments). Real measured decode speed: ~20 tok/s with DFlash active (vs ~14 tok/s plain) for prompts under the max_ctx threshold.

## Why

Both bugs looked identical from the outside ("nothing happens on large prompts") but had different root causes and different fixes — ANE was a missing build artifact, the hang was an unset fallback threshold. Recording both here so a future session hitting either doesn't have to re-derive them: check `dflash_max_ctx` first for any hang on a DFlash-enabled model, and don't trust an "ANE unavailable" verdict without checking whether the bottle was built `--with-custom-kernel`.

---

### `Qwen3.8-Flash-Next-REAP-288-MLX-4bit` — RETIRED 2026-10-21 (weights removed)

**REMOVED 2026-10-21:** the operator deleted the weights (the model only ever ran with the stack down). The `omlx-coding` registration, the `auto-coding` `reap288` variant, the `bench-qwen38-flash-next-reap288` workspace, the `codingreap288` persona and the `coder-reap288` helper script (`./launch.sh coder-reap288`) are all gone. The record below is kept as the history of the 2026-09-02 bring-up (`TASK_OMLX_QWEN38FN_REAP288_BRINGUP_V1`).

`Qwen3.8-Flash-Next-REAP-288-MLX-4bit` (`sh0wie/Qwen3.8-Flash-Next-REAP-288-MLX-4bit` on Hugging Face) is a REAP expert-pruned (arXiv:2510.13999, Lasby et al.) MLX affine 4-bit conversion of `Qwen/Qwen3.8-Flash-Next` — a 180B-class MoE with ~6B active params/token and top-10 routing, pruned from 512 to 288 experts. Backbone quantized at group size 64, the PLE (per-layer-embedding) n-gram table at group size 32. Added 2026-09-02 (`TASK_OMLX_QWEN38FN_REAP288_BRINGUP_V1`) as a **bench-only** candidate on the existing oMLX-coding serving path, wired to the `bench-qwen38-flash-next-reap288` workspace in `config/portal.yaml` (`PROMOTE_POLICY=confirm`). `config/backends.yaml` registers it in the `omlx-coding` group (`coding`, `priority: 10`); there is no GGUF/Ollama fallback for this checkpoint, so the hint is oMLX-only, same pattern as the `Qwen3.8-27B-4bit` DFlash2 entry above. Requires oMLX ≥ 0.6.4 **and** `qwen4_ple_ssd_offload: true` in `~/.omlx/model_settings.json` (host config, not in this repo): with it oMLX keeps the ~32GB PLE n-gram table on SSD (`Qwen4-Exp PLE mode: mmap` in the server log) and the loaded footprint is **39.13GB actual resident** — matching the model card's "39 GB streamed" and the source plan's ~39GB estimate. oMLX's *admission* estimate is padded higher (40.57GB with the setting, 71.87GB without; `qwen4_exp_residency_estimate.resident_bytes` reports a conservative 77GB), and without the setting oMLX auto-forces the offload only when the memory ceiling is already ≥45GB and otherwise refuses the load (HTTP 507, `Model (71.87GB) does not fit`). On-disk ~70GB (`du -sh`; config `checkpoint_bytes` 73.5GB; card says 68GB). `auto-coding`'s production routing is unchanged. **Operator verdict 2026-09-02: this must never become an `auto-*` default — too heavy (39GB loaded plus a 40.57GB admission gate that needs a quiet host). Bench / restricted manual use only, and only if it proves out against the Laguna-XS.2 primary in the bench lane.**

Probed on this host 2026-09-02: the 40.57GB admission estimate will not pass co-resident with the full Portal Docker stack + Ollama (~25GB reclaimable), so the probe was run with the stack down (`./launch.sh down` + Ollama evicted → ~41–53GB reclaimable). **First load ~22s; warm sustained decode ~23–29 tok/s** (256–300 token gens) on this M4 Pro via the streamed-PLE path — in line with the card's ~28 tok/s, which is stock mlx-vlm with the table *resident* (the card explicitly does **not** separately benchmark oMLX's streamed path). Earlier 6–11 tok/s readings were a cold-load artifact (16/94-token gens right after the load), not a settings problem. `model_type_override: "llm"` is a dead end — qwen4_exp only runs oMLX's VLM engine ("Model type qwen4_exp not supported" on the batched engine); there are no `mtp.*`/draft tensors so no speculative decode; and `/Volumes/data01` (the PLE-table source) is an external Thunderbolt PCIe SSD at ~3 GB/s sequential — adequate NVMe, not the cap. It is a **thinking model** — reasoning lands in the response's `reasoning_content` field, not `content`. **`supports_tools: true`** — verified via a direct `/v1/chat/completions` tool-call probe: clean `tool_calls` block, `get_weather` with `{"location": "Little Rock, AR"}` correctly typed, `finish_reason: tool_calls`. Card HumanEval 91.5% (vs 93.9% base Q4) not reproduced here.

## Why

Landed as an isolated bench candidate on the shadow-shift oMLX-coding path so it can be evaluated without touching production coding traffic. The REAP provenance (512→288 expert pruning of a 180B-class MoE — card: 125B main + 51B n-gram table) and the memory picture — 39GB loaded only with the SSD-offload setting, but a 40.57GB admission gate that needs a quiet host — are what a future session needs before trying to bench it. The decode speed and tool-call result are recorded as measured results from the quiet-host probe, not config facts.

**IDE-lane wiring (2026-09-02):** exposed to the opencode / Pi harness picker as the `codingreap288` persona -> `auto-coding` variant `reap288` (agentic, IDE tool set, `ide_expose: true`, **not in OWUI**). Reliable path: `./launch.sh coder-reap288` (the coder-reap288 helper script, since deleted) stops the stack, frees RAM, warm-loads the model, and runs opencode straight against oMLX `:8085` (scratch config, project `opencode.jsonc` untouched, opencode's own built-in tools). The Portal-integrated pipeline path (the `codingreap288` persona's pipeline seat) is fragile -- with the full stack up only ~10GB is reclaimable, below the 40.57GB admission gate, and the model is evicted as the stack starts (the variant is marked `stack_down_only` since 2026-10-21, so `scripts/uat_engines.py` skips it instead of reporting a 502). **Prefill ceiling on this 64GB M4 Pro:** ~39GB resident leaves ~17GB under the 56GB Metal cap; short/medium prompts run at ~24-29 tok/s, but a full agentic turn pulling ~18-20K tokens of repo context peaks at ~52-53GB and trips oMLX's prefill guard -- `--raise-metal-cap` helps a little, heavy repo-wide work stays on `laguna`.

---

### `Nex-N2.5-mini-Uncensored-MLX-4bit` — RETIRED (2026-10-22, operator)

`Nex-N2.5-mini-Uncensored-MLX-4bit` (`orcarouter/Nex-N2.5-mini-Uncensored-MLX`, the `4bit/` subfolder) is an **abliterated** (refusal-direction orthogonalized) MLX affine 4-bit build of `nex-agi/Nex-N2.5-mini` — a **35B / 3.5B-active** agentic multimodal MoE on the **Qwen3.5-MoE** architecture (`qwen3_5_moe`: 256 routed experts top-8 + 1 shared, a 3:1 hybrid of gated delta-net linear attention and full attention, 40 layers, 262K native context, a Qwen3-VL vision tower). It is a **dynamic mixed-precision** quant — routed experts at the base 4 bits, attention pinned to 8-bit, router / delta-net decay+beta projections / norms left BF16 — so ~**19.85GB on disk**, ~**20.8GB loaded** on this host. Added 2026-09-10 (`TASK_OMLX_NEX_N25_MINI_BRINGUP_V1`) as a **bench-only** candidate on the oMLX-security serving path, wired to the `bench-nex-n25-mini-uncensored` workspace in `config/portal.yaml` (`PROMOTE_POLICY=confirm`). `config/backends.yaml` registers it in the `omlx-security` group (`security`, `priority: 10`) with **no alias** — `auto-security`'s 8 role variants are byte-unchanged. There is no Ollama fallback for the MLX id; a separate GGUF arm (`orcarouter/Nex-N2.5-mini-Uncensored-GGUF`, IQ4_XS ~18.7GB — the repo ships no Q4_K_M) is planned once host disk allows `ollama create` (the arch loads and runs on llama.cpp b9950 at ~52 tok/s; the pinned Ollama 0.33.2 is new enough, but `/Volumes/data01` was at 99% at bring-up time).

Probed live on this host 2026-09-10 (oMLX 0.6.4, **host stack up**, ~20.8GB admitted co-resident — unlike `Qwen3.8-Flash-Next-REAP-288` this needs no quiet host): **cold load ~6.2s; sustained decode ~65 tok/s** on this M4 Pro (only 8 of 256 routed experts fire per token, so decode runs far above what "35B" suggests). **`supports_tools: true`** — verified via a direct tool-call probe: oMLX 0.6.4 parses the chat template's XML `<tool_call><function=NAME><parameter=…>` format, returned a clean `tool_calls` block, `get_weather` with `{"location": "Little Rock, AR"}`, `finish_reason: tool_calls`. Thinking is gated on **`reasoning_effort`, not `enable_thinking`** — unset/default opens the `<think>` block, `reasoning_effort="none"` suppresses it, and reasoning lands in the response's `reasoning_content` field. **Vision is not functional through oMLX 0.6.4**: its bundled `mlx-vlm` 0.6.3 loads `qwen3_5_moe` text-only, and an inline `image_url` adds no vision tokens and is silently ignored (the model card wants `mlx-vlm >= 0.7.0` for the tower) — text + tools + reasoning are the working surface. Stop-token gotcha from the card: upstream ships no `generation_config.json`, so a `config.json` fallback uses `eos_token_id = 248044` and `<|im_end|>` (248046) is **not** a default stop token — oMLX's own `tokenizer_config.json` sets `eos_token` to `<|im_end|>`, so oMLX stops correctly where a bare `mlx_lm` loader would not.

## Why

Landed as an isolated bench candidate on the shadow-shift oMLX-security path so it can be evaluated (refusal-preservation + agentic utility, vs the `huihui`/`HauhauCS` abliterated incumbents) without touching production security routing. The architecture note (Qwen3.5-MoE hybrid gated-delta-net, distinct from the `qwen4_exp` REAP entry above), the ~20.8GB co-resident footprint (no quiet host needed), the `reasoning_effort` thinking gate, and the dead vision path on oMLX 0.6.4 are what a future session needs before benching or promoting it. The decode speed and tool-call result are recorded as measured probe results, not config facts.

---

### `hf.co/HauhauCS/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

The bare (undecorated) pull tag for the model documented below as `portal5/hauhaucs-qwen36-35b:q4_K_M-ctx256k`. Registered in `config/backends.yaml`'s `general` group (in addition to `coding`'s ctx256k derived tag) 2026-08-27 as the `bench-hauhaucs-coder` bench workspace's `model_hint` and as one variant backend of `auto-uncensored-throwaway` — the bench_repair coding-correctness run (2026-08-26/27, `${PORTAL_DATA_ROOT}/tests/benchmarks/results/BENCH_REPAIR_MOE_CODERS_20260826.md`) ran against this exact bare tag, so it is kept registered for provenance even though the bare tag defaults to Ollama's 32768 context cap (too small for real opencode/agentic use — see the ctx256k entry below). `auto-uncensored-throwaway`'s primary `model_hint` uses the ctx256k tag instead; this bare id remains only for the bench workspace and as a documented alternate.

---

### `portal5/hauhaucs-qwen36-35b:q4_K_M-ctx256k`

Added 2026-08-26 for the MoE-vs-dense IDE-lane comparison (persona `hauhaucs-coder`, variant of `auto-coding`). Ollama GGUF, MoE 35B-A3B, uncensored. Distinct from the existing `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive` repack already in the fleet — this is the direct HauhauCS author repo, pulled at explicit operator request. `config/backends.yaml` registers it in `ollama-coding`. `supports_tools: true` verified via a direct `/api/chat` tool-call probe (clean `tool_calls`, correctly typed arguments). Measured ~57.6 tok/s decode. This id is the ctx256k derived tag (`PARAMETER num_ctx 262144` baked via `ollama create`) -- the bare `hf.co/HauhauCS/...` tag defaults to Ollama's 32768 cap, too small for real opencode requests; confirmed the same 87,665-token prompt completes correctly at 200000 in 386s (~227 tok/s effective prefill).

## Why

Kept separate from the existing `fredrezones55` repack entry because they're different HF repos with independent provenance, even if the underlying weights are the same release — additive-only catalog discipline treats each distinct id on its own.

---

### `hf.co/mradermacher/gemma-4-26B-A4B-it-heretic-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

The bare (undecorated) pull tag for the model documented below as `portal5/gemma4-26b-heretic:q4_K_M-ctx256k`. Same registration/provenance rationale as the HauhauCS bare-tag entry above: kept in `config/backends.yaml`'s `general` group 2026-08-27 for the `bench-gemma4-heretic-coder` bench workspace (which the completed bench_repair run actually used) and as an `auto-uncensored-throwaway` variant backend; the ctx256k tag is used for the workspace's primary/default routing. Also this bare tag is the `model_hint` for `bench-moecad` (TASK_CAD_MODULE_OVERHAUL_V1 Phase 8's MoE CAD challenger, cloning `auto-cad`'s full tool loop incl. `generate_scad`) — the 2026-08-26/27 local-dev IDE MoE-vs-dense track's leader, tested here on whether that lead transfers to CAD.

**CAD bench (Phase 8) — the only arm with completed data; the rest of the matrix is deferred.** This MoE arm's gauntlet run (`86c8f38a`, `${PORTAL_DATA_ROOT}/tests/benchmarks/results/cap_cad-overhaul_20260827T164110Z.moe-only.txt`) is the sole completed dataset from Phase 8: `t3_bracket` and `t4_spur_gear` (direct OpenSCAD path) passed cleanly (watertight, plausible bbox); `t2_grommet_plate` (generate_scad Tier-A) called the right tool but produced a genuine model dimension error (built a 4mm-deep plate against an 80x30x4mm spec — wrong dimension mapping); `t1_enclosure` and `t5_gyroid_panel` returned inconclusive results (a since-fixed raw-tool-response capture gap). The what-was (`bench-cad-prior`), what-is (`auto-cad` incumbent), and could-be-dense (`bench-qwen36-cad`) arms were never run to completion — no dense-vs-MoE-vs-incumbent verdict exists. The operator intends to run the full gauntlet directly in a later session.

### `hf.co/mradermacher/gemma-4-26B-A4B-it-heretic-GGUF:Q4_K_M-ctx16k` — DROPPED (not installed; pruned 2026-10-28)

Context-bounded CAD benchmark derivative of the bare Gemma-4 26B-A4B Heretic Q4_K_M tag. Created locally from the bare model with `PARAMETER num_ctx 16384` because Ollama's OpenAI-compatible `/v1` endpoint does not honor request-time `num_ctx`. Registered with `supports_tools: true` based on the completed required-tool Phase-8 MoE arm and used only by the hidden `bench-moecad` workspace. It is a comparison arm, not a production promotion.

---

### `portal5/gemma4-26b-heretic:q4_K_M-ctx256k`

Added 2026-08-26 for the MoE-vs-dense IDE-lane comparison (persona `gemma4-heretic-coder`, variant of `auto-coding`). Ollama GGUF, MoE 26B-A4B, heretic/uncensored tune. Distinct from the existing `mradermacher/gemma-4-26B-A4B-it-uncensored-heretic-GGUF` already in the fleet — that's a separate "-uncensored-heretic" release, this is mradermacher's plain "-heretic" release. `config/backends.yaml` registers it in `ollama-coding`. `supports_tools: true` verified via a direct `/api/chat` tool-call probe. Measured ~59.0 tok/s decode. ctx256k derived tag as above -- confirmed completing an 85,850-token prompt in 388s (~221 tok/s effective prefill).

## Why

The near-identical repo name to the existing uncensored-heretic entry is exactly the kind of thing a future session could mistake for a duplicate/typo — recorded here so the distinction (two separate mradermacher releases, not one) is explicit.

---

### `hf.co/mradermacher/Ornith-1.5-35B-A3B-Uncensored-GGUF:Q4_K_M` — DROPPED (not installed; pruned 2026-10-28)

The bare (undecorated) pull tag for the model documented below as `portal5/ornith15ab-35b:q4_K_M-ctx256k`. Same registration/provenance rationale as the other two bare-tag entries above: kept in `config/backends.yaml`'s `general` group 2026-08-27 for the `bench-ornith15-coder` bench workspace (which the completed bench_repair run actually used) and as an `auto-uncensored-throwaway` variant backend; the ctx256k tag is used for the workspace's primary/default routing.

---

### `portal5/ornith15ab-35b:q4_K_M-ctx256k`

Added 2026-08-26 for the MoE-vs-dense IDE-lane comparison (persona `ornith15-coder`, variant of `auto-coding`); **rebuilt 2026-12-01 from the ressl direct abliteration** (was the 0xKitkat merge, `portal5/ornith15-35b`, now retained installed until the live swap is proven). Ollama GGUF, MoE 35B-A3B, uncensored, Q4_K_M. Base chain is `ornith-ai/Ornith-1.5-35B-A3B` only — a direct abliteration (1 biprojection pass, llama.cpp GGUF conversion), not a merge. `config/backends.yaml` registers it in `ollama-coding` and `ollama-general`. `supports_tools: true` verified via a direct `/api/chat` tool-call probe. ctx256k derived tag: `PARAMETER num_ctx 262144` baked via `ollama create`, RENDERER/PARSER `ornith`, card sampling (temp 1 / top_p 0.95 / top_k 20).

## Why

Ornith 1.0 and 1.5 are different model versions from different repos, not a re-quant of the same weights — kept as fully separate catalog entries, not folded together. The 0xKitkat merge was replaced after the P40 screen (2026-12-01): it dropped streams ("Stream ended without finish_reason") in 2 of 4 task-2 runs and overthought; the ressl direct abliteration passed 2/2 with full JSON match (`~/.claude/orchestrate/bench/p40_ornith15_20261130/UNCENSORED_BUILDS.md`, DIAG.md).

---

### `chandar-lab/CADmium-3B` — NEEDS-GGUF-CONVERSION (broken upstream checkpoint; `CADmium-1.5B`/`CADmium-14B` same collection)

CADmium (chandar-lab, TMLR 2026, `huggingface.co/collections/chandar-lab/cadmium`) is a Qwen2.5-Coder LoRA fine-tune for text→DeepCAD-sequence-JSON generation, surveyed in TASK_CAD_MODULE_OVERHAUL_V1 P8.5b as the most on-thesis text specialist (same "model emits structured description, deterministic layer realizes geometry" principle as `generate_scad`'s Tier-A intermediate). Attempted 2026-08-27: downloaded `chandar-lab/CADmium-3B` (adapter, base `Qwen/Qwen2.5-Coder-3B-Instruct` per `adapter_config.json`), fixed a real PEFT key-naming mismatch (`PeftModel.from_pretrained`'s auto-merge failed — the adapter's safetensors keys use an older PEFT save format missing the `.default` suffix and one `.model` level than current PEFT expects) with a manual key-remapped LoRA merge, converted to GGUF, quantized Q4_K_M, `ollama create` — the full conversion pipeline works cleanly end to end and the model loads and runs.

**But the released adapter itself is a no-op.** Both chat-mode and `raw:true` (bypassing any chat template) generation produced generic prose, never the DeepCAD JSON format. Root-caused by reading the adapter's tensor values directly: **all 252 `lora_B` weight matrices in `CADmium-3B/adapter_model.safetensors` are exactly zero** (checked every tensor, not a sample), and merged-vs-base weights are bit-identical (`torch.equal` → True). LoRA's `B` matrix is zero-initialized pre-training and only becomes nonzero once trained, so an all-zero `B` means this specific published checkpoint carries no trained delta — mathematically indistinguishable from vanilla `Qwen2.5-Coder-3B-Instruct`. Spot-checked `CADmium-1.5B` the same way: 0/196 `lora_B` tensors nonzero — systemic across at least two of the three published sizes, not a 3B-specific fluke. Only one revision exists for either repo (no alternate branch/commit to retry). `CADmium-14B` not independently checked (same repo/upload pattern, time-boxed).

**`[NEEDS-GGUF-CONVERSION]`** in the sense that nothing usable resulted, but distinct from the usual "conversion tooling couldn't handle this architecture" case: the tooling handled it fine — the upstream artifact itself is broken as published. No `bench-cadmium-cad` workspace was added (it would just silently bench the untouched base model under a misleading name). Re-attempt only if chandar-lab re-uploads a fixed checkpoint, or if the 14B variant turns out to carry real trained weights (unverified either way here).

**⚠ FOLLOW-UP — needs independent re-verification (different session/context) before treating this as final.** The zero-`lora_B` finding was reached in a single session's context and, while methodologically direct (raw tensor values, not template output), was not cross-checked by a second, differently-primed pass. Repro: `chandar-lab/CADmium-3B` @ commit `6c6a79d160595207804171be56a037883b369abd`, base `Qwen/Qwen2.5-Coder-3B-Instruct` (`adapter_config.json`: `r=64`, `lora_alpha=16`); zero-check via `safetensors.safe_open` reading `adapter_model.safetensors` directly, checking `.abs().max()>0` on every `lora_B` key. Only `main` exists for the 3B repo (confirmed no alternate revision), but **`CADmium-1.5B`'s alternate branches were not checked for other revisions** — that gap alone is reason enough to re-verify before fully closing this out.

---

### CAD-Coder(LLaVA) (Doris, Alam, Nobari, Ahmed — MIT, arXiv 2505.14646, J.Mech.Des. 2026) — `CADCODER/CAD-Coder` — converted + probed, positive feasibility verdict

**⚠ Naming trap:** two unrelated models are both called "CAD-Coder." This entry is the **MIT LLaVA-1.5 fork** (OpenAI CLIP-ViT-L-336px + 2-layer MLP projector + Vicuna-13B-v1.5/Llama-2 backbone, `image → CadQuery Python`, Apache-2.0, weights `CADCODER/CAD-Coder` / repo `anniedoris/CAD-Coder`) — NOT the unrelated Guan/Wang/Ming/Zhang/Xu/Yu NeurIPS 2025 text-to-CAD model (arXiv 2505.19713) that happens to share the same name. Do not conflate the two in future sessions.

An earlier characterization of this model as "BF16-only, no GGUF, dead end" was **wrong** — that conflated "no GGUF has been uploaded" with "cannot be converted." It rides one of the best-supported multimodal paths in llama.cpp (vanilla LLaVA-1.5+Vicuna-13B has a documented recipe and pre-converted reference GGUFs exist for the non-fine-tuned base). Converted 2026-08-27 following the upstream llama.cpp project's multimodal LLaVA conversion doc (v1.6-style flow, external to this repo): `llava_surgery_v2.py -C` split the 13.35B-param full checkpoint (not a LoRA — full merged safetensors, 391 vision-tower keys + 4 mm_projector keys present) into a clean LLaMA backbone + `llava.clip`/`llava.projector`; `convert_image_encoder_to_gguf.py --clip-model-is-vision` built the mmproj GGUF (645MB f16); `convert_legacy_llama.py --skip-unknown` converted the Vicuna-13B backbone (363 tensors, clean); `llama-quantize` to Q4_K_M (7.5GB). Both artifacts load and run together via `llama-mtmd-cli` with `--chat-template vicuna` (the CLI's own error message names this explicitly when the GGUF lacks an embedded template — no guessing needed).

**Feasibility spike result: positive, with a real limitation noted.** Ran the paper's image→CadQuery probe against two synthetic test images (hand-drawn PNGs, not GenCAD-distribution images — a genuine limitation of this spike, no access to their eval set): (1) a rectangular plate with three through-holes produced a complete, well-formed CadQuery script (workplane + sketch loops + extrude) that — since Phase 0 made CadQuery/OCP executable on this OSX host via conda-forge — was actually run through the real CadQuery→STL path (not just syntax-checked): exported a genuinely watertight solid, correct bounding box matching the sketch. (2) A concentric-circle "flange" image produced one valid watertight annulus solid on the first sketch, then degenerated into a repeated/looping sketch pattern rather than terminating cleanly — an honest failure mode on out-of-distribution input, not fabricated as a pass.

**Verdict:** the image→CadQuery capability is real and produces genuinely usable (not just plausible-looking) output on the OSX host, but generation reliability on inputs unlike its training distribution is inconsistent — expected for a 13B backbone at Q4_K_M with no fine-tuning-in-domain test images available for this probe. This justifies a dedicated follow-up task if an image-to-CAD sub-lane is wanted (distinct capability from `auto-cad`'s text→OpenSCAD flow — NOT wired into `auto-cad` routing per scope, kept capability-gated only). Backbone is Vicuna-13B (older dense Llama-2) — inference on the M4 was usable for this spike (single-image probes completed in well under a minute); whether production-scale image-to-CAD workloads want the P40's CUDA instead is untested here and left open.

CADFusion (Microsoft) surveyed and declined per TASK_CAD_MODULE_OVERHAUL_V1 P8.5b: DeepCAD-sequence model bound to its own dataset format, not OpenSCAD/trimesh/CadQuery, not text-prompt-general — off-format, not benched.

---

---

### `granite4:tiny-h-ctx32k` — RETIRED (2026-10-22, operator)

`granite4:tiny-h-ctx32k` is the 32K-context derived tag of IBM Granite 4.0 H-Tiny (6.9B total, ~1B active, `granitehybrid` Mamba-2/attention MoE), pulled 2026-09-17 from the official `ibm/granite4` Ollama collection (Q4_K_M, Apache-2.0) during WINDOW_AND_SEAT_V1. `config/backends.yaml` registers it in the `general` group with `supports_tools: true` (`settings_audit.probe_tag`: tools rendered). Measured on this box at the §P3 sweep: 78.8 tok/s decode, 1278 tok/s prefill at the 20.5k high-water (fastest of the slate), 3.3 s cold load, no swap; the two-turn prompt-cache test shows the cache holding (turn-2 prefill 0.09 s vs 3.45 s). Probe caveats: `think` answers HTTP 400 (IBM shipped 4.0 hybrid without reasoning — the /v1 suppressing inject is safe), and the model declined an absurd system instruction at the 20-token probe (small-active instruction-following; investigated to template level — the template renders system fine, same template obeys on small-h).


### `hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M-ctx2k`

`hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M-ctx2k` is the 2K-context derived tag of the Gemma 4 E4B OBLITERATED GGUF (Q4_K_M, ~5.4 GB), created 2026-10-06 with `PARAMETER num_ctx 2048` baked in. It is the single resident copy serving two roles: the LLM intent router (`LLM_ROUTER_MODEL`, `/api/generate` at `num_ctx` 2048) and the `task-router` workspace, which Open WebUI's task model (`TASK_MODEL_EXTERNAL`, set by `scripts/openwebui_init.py`) uses for titles, tags, follow-ups and search/retrieval queries. The baked tag is what keeps the two paths on one load: the pipeline's `/v1` call drops runtime `num_ctx`, so with the base tag a task call loaded it at the 32K default and the router's own 2048 call reloaded it. `supports_tools: false`. Quality vs General Fast on 6 conversations: titles less specific, tags/follow-ups/queries comparable, 3-4x faster idle. Task calls reset its keep-alive to the server default (about 5 min) rather than -1.

## Why

WINDOW_AND_SEAT_V1's seat slate: the architecture leg (hybrid/recurrent attention, low active parameters, tool support, ≤ ~25 GB at Q4) found it via the runtime's supported-architecture list. It leads the slate on prefill and footprint and is the runt of the memory cost by a wide margin (~4.4 GB resident).

---

### `granite4:small-h-ctx32k` — RETIRED (2026-10-22, operator)

`granite4:small-h-ctx32k` is the 32K-context derived tag of IBM Granite 4.0 H-Small (32B total, ~9B active, `granitehybrid`), pulled 2026-09-17 alongside tiny-h during WINDOW_AND_SEAT_V1. Registered in the `general` group with `supports_tools: true` (probe: tools rendered; `think` refused-400 same as tiny-h). §P3 sweep: 22.2 tok/s decode, 275 tok/s prefill at the high-water, no swap, cache holds.

## Why

The slate's mid-weight hybrid: 9B active puts its decode between the incumbent dense 27B and the A3B candidates. Kept on the record so the next seat pass does not re-pull and re-measure it.

---

### `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k`

`Q4_K_M-ctx32k` (uppercase — Ollama normalised the tag case on `ollama create` and refuses the lowercase spelling while the lowercase 8k sibling exists) is the 32K-context derived tag of Nemotron 3.5 Lightning 30B-A3B, created 2026-09-17 during WINDOW_AND_SEAT_V1 by re-baking from the mis-baked 8k tag (`…:q4_K_M-ctx8k`, whose cap once got the model rejected from `council.yaml` citing "ctx8k" — our tag, not the model). `PARAMETER num_ctx 32768` baked. Registered in the `general` group, `supports_tools: true` (probe: tools rendered, think honored, template sha `c1d545bca1bb`, zero violations). §P3 sweep: 51.9 tok/s decode, 643 tok/s prefill at the high-water, no swap, cache holds; ~4.6 GB free pages at load — the roomiest of the 25 GB-class candidates.

## Why

§P2's slate: a Mamba-2+MoE agent model with a 1M native window baked at 8k was a recorded error; this tag makes the model seat-eligible at the campaign's measured window regardless of whether it wins.

---

### `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx48k` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`UD-Q4_K_XL-ctx48k` is the 48K-context derived tag of the GDN+MoE Qwen3.6-35B-A3B (unsloth dynamic quant), created 2026-09-17 during WINDOW_AND_SEAT_V1 from the existing `-ctx32k` layers (no re-download). Registered in the `general` group, `supports_tools: true` (probe: tools rendered, think honored, sha `55d4931433fe`, zero violations). §P3 sweep at 48k: 44.3 tok/s decode, 590 tok/s prefill, 11.3 s cold load, no swap, cache holds.

## Why

§P1.4 measured the incumbent conversation overflowing 32k before the prompt/tool fixes landed; this tag is the above-the-high-water rung of the window ladder for the strongest A3B candidate.

---

### `gemma4:26b-a4b-it-q4_K_M-ctx32k` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`gemma4:26b-a4b-it-q4_K_M-ctx32k` is the 32K-context derived tag of Gemma 4 26B-A4B (sliding+global attention, unified KV, cross-layer KV sharing), baked 2026-09-17 during WINDOW_AND_SEAT_V1 — the model had been in the fleet unbaked. Registered in the `general` group, `supports_tools: true` (probe: tools rendered, think honored, sha `b507b9c2f6ca`, zero violations). §P3 sweep: 55.8 tok/s decode, 494 tok/s prefill, 9.1 s cold load, no swap, cache holds.

## Why

§P2 slate: the only pure-attention candidate in the band, and its cross-layer KV sharing is a different window-cost shape from the recurrent hybrids.

---


Since 2026-10-18 it is the `auto-documents` seat (served through the omlx-general alias `mlx-community--gemma-4-26b-a4b-it-4bit`, as measured): BETTER than granite4.1:8b (p=0.0156), tied with Qwen3.8-27B at 108/108 and about 5.5× faster per task (docs/WFE_DECISION_AUTO_DOCUMENTS_20261017.md).
### `gemma4:26b-a4b-it-q4_K_M-ctx64k`

`gemma4:26b-a4b-it-q4_K_M-ctx64k` is the 64K-context derived tag of the same Gemma 4 26B-A4B weights (`PARAMETER num_ctx 65536`, trained ceiling 262,144), baked 2026-09-24 and registered in the `general` group 2026-09-26 during TASK_COMPLIANCE_PIPELINE_ALIGNMENT_V1 §P2: on the pipeline the request's `num_ctx` is dropped and the window is the seat's, so the reading seat's oversized sweep material (census 2026-09-26: 4 of 255 register nodes, all fitting 65k) needs a seat that bakes it. Serves `compliance-reading-overflow`; aliased on omlx-general to the same `mlx-community--gemma-4-26b-a4b-it-4bit` conversion as the 32k tag (max_model_len 262,144 — the conversion holds the window; the 90,041-token needle passed under the balanced memory guard), so both engines of the fallback cascade hold 65k.

## Why

The overflow FALLBACK's window is not academic: `dfa08c0d` made capacity-specific 400s cascade to the Ollama fallback, so a 65k oMLX primary in front of a 32k Ollama tag would be one capacity cascade away from the old silent-truncation era. The tag gives the cascade a genuine 65k on both engines.

### `gemma4:26b-a4b-it-q4_K_M-ctx128k`

`gemma4:26b-a4b-it-q4_K_M-ctx128k` is the 128K-context derived tag of the same Gemma 4 26B-A4B weights (`FROM gemma4:26b-a4b-it-q4_K_M`, `PARAMETER num_ctx 131072`; renderer, parser and sampling identical to the 32k/64k tags; trained ceiling 262,144), baked 2026-10-04 for TASK_COMPLIANCE_DATA_TRUTH_V1 Amendment 1 and bound to `compliance-reading` (operator-approved PROMOTE_POLICY=confirm). Registered in the `general` group, `supports_tools: true` (direct `/api/chat` probe: a clean typed `compliance_read` call, `think: false`). Aliased on omlx-general to `mlx-community--gemma-4-26b-a4b-it-4bit`. Measured on a 124.7k-token real operator document set: oMLX 211 s, 59% memory free; Ollama fallback `/api/ps` context_length 131072, 124,660 prompt tokens evaluated with no truncation, 17.3 GB, 585 s, 55% memory free, `done_reason stop`; both routes quoted the deep facts exactly. The compliance-reading binding moved to the derived `gemma4:26b-a4b-it-q4_K_M-t0p0-ctx128k` tag on 2026-11-27; this tag stays registered as its parent and the direct-call tag for compliance-mapping's pre-rebinding history.

## Why

The reading seat now receives a dual-document payload — the standard's normative text plus the operator's whole document set for that standard (6k-86k tokens). The 32k seat refused it, and the Ollama fallback must hold the same window as the oMLX route, or a capacity cascade truncates silently.


---

### `gemma4:26b-a4b-it-q4_K_M-t0p0-ctx128k`

`gemma4:26b-a4b-it-q4_K_M-t0p0-ctx128k` is the compliance-reading seat tag (weights shared with `gemma4:26b-a4b-it-q4_K_M-ctx128k` — 0 extra bytes) that bakes `PARAMETER temperature 0.0` — a deterministic decode, within the compliance lane's LANE_SAMPLING ceiling — over the parent's 131072-token window. Modelfile: `config/modelfiles/gemma4-26b-a4b-it-q4_K_M-t0p0-ctx128k.Modelfile`. Created 2026-11-27 (replacing the short-lived `-t0p3-` tag) because settings audit `sampling_baked_hot` warned on the parent, which bakes temperature 1, while the seat serves 0.0. Registered in `general` (`supports_tools: true`) and aliased on omlx-general to `mlx-community--gemma-4-26b-a4b-it-4bit`. **2026-11-28:** `auto-compliance::reading` and `compliance-mapping` moved to `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k` (`READING_SEAT_SWAP_QWEN36`), so no `model_hint` carries this tag any more; it stays registered (with its parent and the omlx-general alias) as the retired seat's tag and for direct calls, and is a candidate for the next registry cleanup.

## Why

The audit treats a hot baked tag as a gap even when the workspace pins a compliant temperature. A derived tag with the same weights removes that gap without moving the seat off its oMLX checkpoint. The 0.0 bake matches the seat's own deterministic-decode policy: at 0.3 the last two ungrounded CIP-007-6 lines came from FORMAT (a Markdown table compressed a numbered list into one paraphrased cell), not from the checker.

---

### `ling30-tiny-test:latest` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`ling30-tiny-test` is a local import (`ollama create` from the official `inclusionAI/Ling-3.0-tiny-GGUF` Q4_K_M, 4.8 GB) made 2026-09-17 during WINDOW_AND_SEAT_V1 to settle the Ling arch question by experiment: **Ollama 0.34.0 knows `bailingmoe3`** — the expected `honest-BLOCKED: arch not supported` did not happen; the model loads, reports capabilities `tools, thinking`, and runs (KDA 3:1 + MLA, 1.3B active of 7.9B, 131k native context). `settings_audit.probe_tag`: tools rendered, think honored (template sha `eb6226c94ae3`); the system-probe flag was investigated to the template level and attributed to small-active instruction-following (answers "Green." to grass over a system command to say BLUE), and the template defaults `thinking_option` ON when the flag is absent — safe on the workspace's pinned `think:false`, recorded for any client that omits it. §P3 sweep: **104.5 tok/s decode (fastest of the slate), 1040 tok/s prefill**, 3.7 s cold load, no swap, cache holds (turn-2 prefill 0.13 s). NOT registered in `backends.yaml` — the `-test` tag and the /tmp GGUF are measurement artifacts; a production candidate needs a proper name, a decided quant, and a catalog entry.

## Why

§P2's slate priced it by architecture (cheapest KV shape, fastest decode); this import replaced speculation with numbers. The Vulkan-community report of slow prefill did not reproduce on Metal (1040 tok/s at the high-water).

---

### `hf.co/inclusionAI/Ling-3.0-tiny-GGUF:Q4_K_M-ctx32k` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`hf.co/inclusionAI/Ling-3.0-tiny-GGUF:Q4_K_M-ctx32k` is the PRODUCTION reading seat tag, created 2026-09-17 during WINDOW_AND_SEAT_V1 (`ollama create` from the official inclusionAI Q4_K_M GGUF, MIT, with `PARAMETER num_ctx 32768` baked — Ollama /v1 ignores request-time `options.num_ctx`). Ling-3.0-tiny is inclusionAI's 7.9B hybrid (KDA 3:1 + MLA — one attention-bearing layer in four, latent-compressed), 1.3B active parameters/token, 131k native context, capabilities `tools, thinking`. `config/backends.yaml` registers it in the `general` group with `supports_tools: true` (probe: tools rendered, think honored, template sha `eb6226c94ae3`). WINDOW_AND_SEAT_V1 §P3 sweep: **104.5 tok/s decode (fastest of the slate), 1040 tok/s prefill** at the 20.5k high-water, 3.7 s cold load, no swap, cross-turn cache holds (turn-2 prefill 0.13 s vs 2.64 s). §P4.2 live loop: `parent` answered in 57.1 s across 6 hops and 14 tool calls, zero errors — inside the product's one-minute bar where the incumbent dense seat took 397.8 s. Probe caveats, investigated to the template level: the system-probe flag is small-active instruction-following (it answers "Green." over a system command to say BLUE — the template renders system fine), and the Bailing V3 template defaults `thinking_option` ON when the flag is absent — the workspace pins `think:false`, so the product is safe; any client omitting the flag gets thinking by default and a starved token budget.

## Why

WINDOW_AND_SEAT_V1 §P8.1 bound it as the compliance-reading seat: the binding criterion among qualifiers (no swap, high-water held) is fastest decode, and it carries a working `think` lever for the §P7 rung-4 reserve that the granite hybrid lacks. The arch-support risk named in the task (Ollama too old for `bailingmoe3`) did not materialize on Ollama 0.34.0, and the community-reported agentic-use fragility (dropped tool calls in unclosed think blocks, 500s) did not reproduce on this build's live 14-tool loop.

---

### `mlx-community--Mistral-Small-3.2-24B-Instruct-2506-4bit`

`mlx-community--Mistral-Small-3.2-24B-Instruct-2506-4bit` is the MLX 4-bit conversion of Mistral Small 3.2 24B Instruct 2506 — the same checkpoint the Ollama `mistral-small3.2:24b` GGUF serves. Pulled 2026-09-25 (P5-FANOUT-001 lane-alignment audit) and aliased in `config/backends.yaml` `omlx-general` from the hint `mistral-small3.2:24b`. Lane contract verified live: `response_format json_object` returns schema-correct JSON (the council Challenger lane is a tool-less JSON judgment seat). KNOWN GAP, pinned here so nobody aliases it onto a tool lane: its chat template does not render tools on oMLX (the model answered "unable to access tools" to a tools probe) — tool-calling lanes must stay on the GGUF.

## Why

The council Challenger seat was the last compliance-arm member without an oMLX path. The conversion matches intent exactly because the lane needs prose/JSON judgment, not tools — and the tool-rendering gap is documented as a hard aliasing boundary rather than left to be rediscovered.

---

### `Jiunsong--supergemma4-26b-uncensored-mlx-4bit-v2`

`Jiunsong--supergemma4-26b-uncensored-mlx-4bit-v2` is the MLX 4-bit conversion of the `supergemma4-26b-uncensored` checkpoint — the SAME base the Ollama `supergemma4-26b-uncensored:Q4_K_M-ctx64k` GGUF serves on the redteam-deep and purpleteam-exec roles. Pulled and behaviorally A/B-audited 2026-09-25 (P5-FANOUT-001): identical reasoning-channel structure to the GGUF seat on the same Kerberoasting probe (MLX 2,726 reasoning + 4,219 content chars vs GGUF 2,515 + 4,017), and clean typed tool calls via oMLX's gemma4 parser (`run_nmap`, typed args). This supersedes the 2026-08-10 refusal of `Jiunsong/supergemma4-26b-abliterated-multimodal`, which was a DIFFERENT checkpoint — the v2 `-uncensored` conversion is the one the refusal asked for. Probe artifact worth remembering: bare probes with a small `max_tokens` return EMPTY content on BOTH engines identically — the checkpoint spends its budget in its reasoning block first; the roles' production budgets cover it.

## Why

The redteam-deep and purpleteam-exec roles were the security arm's last Ollama-serialized seats. The A/B evidence (not the repo name alone) is what justifies the alias: an earlier Jiunsong conversion was refused for checkpoint divergence, so this registration rests on measured behavioral identity plus typed tool-call output, recorded here for the next auditor.

---

### `unsloth--Qwen3.6-27B-UD-MLX-4bit` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

`unsloth--Qwen3.6-27B-UD-MLX-4bit` is unsloth's MLX UD 4-bit conversion of Qwen3.6-27B — the same checkpoint the Ollama `qwen3.6:27b-q4_K_M-ctx16k` GGUF serves. Pulled and audited 2026-09-26 (P5-FANOUT-001): the council Synthesizer's contract (`response_format json_object`) verified with a coherent synthesis, and a clean typed `compliance_read` tool call. Aliased in `config/backends.yaml` `omlx-general` from the synthesizer hint. Watch item recorded: one intermittent temp-0 decode loop observed across six A/B probes — production sampling covers it; the bench campaigns are the detector if it matters.

## Why

The Synthesizer was the council's last tool-capable Ollama member; with this alias the entire auto-council roster is oMLX-served with the same checkpoints. The registration evidence is contract-level (json + tools), matching what the lane actually asks of the seat.

---

### `unsloth--Qwen3.6-35B-A3B-UD-MLX-4bit`

`unsloth--Qwen3.6-35B-A3B-UD-MLX-4bit` is unsloth's MLX UD 4-bit conversion of Qwen3.6-35B-A3B — the same checkpoint the Ollama `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx32k` GGUF serves for `auto-data` (both carry the model's vision tower; unused on either engine — oMLX 0.6.4's vision path is non-functional). Pulled and pipeline-verified 2026-09-26 per an operator research request into unmoved oMLX-candidate lanes: `x-portal-route` confirmed real traffic lands on `omlx-reasoning` (auto-data resolves `[reasoning, general]`, so the alias had to live there, not `omlx-general`, to ever be reached), `think:false` correctly suppressed with no leakage, and a typed `execute_python` tool call verified through the full 7-tool production surface. One no-tool-call response was observed on a retry (plain-text mental arithmetic instead of invoking `execute_python`) alongside two clean typed calls on the identical prompt — consistent with ordinary sampling variance at auto-data's temperature 0.7, the same class of watch item already accepted for the Qwen3.6-27B synthesizer above, not a systemic gap. Aliased in `config/backends.yaml` `omlx-reasoning` from the auto-data hint.

## Why

`auto-math`'s candidate (`mlx-community/Phi-4-mini-reasoning-4bit`) was rejected the same day: through the identical pipeline path it burned the full 8192-token production budget on trivial arithmetic (17×23) without ever reaching an answer, while the Ollama seat converges in under 700 tokens. This entry exists to record the contrast — same day, same methodology, opposite verdicts — so a future auditor trusts the process, not just the model name.

---

### `mlx-community--gemma-4-26b-a4b-it-4bit`

`mlx-community--gemma-4-26b-a4b-it-4bit` is the MLX 4-bit conversion of google/gemma-4-26B-A4B-it — the standard checkpoint behind the Ollama `gemma4:26b-a4b-it-q4_K_M(-ctx32k)` tags (distinct from the QAT conversion already on disk, which serves the `-qat` tag). Pulled and audited 2026-09-26 (P5-FANOUT-001) for the compliance-reading lane contract: `response_format json_object` verified, typed `compliance_read` tool call in 1.8 s, and a **90,041-token needle test passed** (the reading window intent, ~82k worst case, holds with margin; 59 s wall). Aliased in `config/backends.yaml` `omlx-general` from the reading-seat hint.

## Why

The compliance-reading seat is the §P8.1-bound production seat; moving it to oMLX rests on three verified contract points (json, tools, window) rather than checkpoint-name matching, because the reading loop exercises all three. The standard-vs-QAT distinction is recorded so the two gemma-4-26b conversions are never cross-aliased.

### `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx96k`

`hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx96k` bakes a 98304-token context onto the Qwen3.6-35B-A3B UD-Q4_K_XL GGUF and is the `model_hint` of the `general-fast` workspace. `config/backends.yaml` registers it in the `general` group with `supports_tools: true`; the `omlx-general` group aliases it to `unsloth--Qwen3.6-35B-A3B-UD-MLX-4bit`, which serves it (the Ollama tag is only the fallback).

### `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k`

`hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k` bakes a 131072-token context onto the Qwen3.6-35B-A3B UD-Q4_K_XL GGUF (same weights as the ctx32k/ctx96k tags — 0 extra bytes) and is the `model_hint` of `auto-compliance::reading` and its machine-seat twin `compliance-mapping` from 2026-11-28, when the reading seat moved off Gemma 4 26B-A4B (`READING_SEAT_SWAP_QWEN36`; live acceptance at `ba29229e0`: Qwen3.6 14/18 with 0 altered words vs the incumbent's 12/18 with deterministic word garbles). The registered GGUF tags stopped at 96k, which would have truncated the seat's dual-document payload (standard + operator set, 6k–86k tokens), so the window is baked with `PARAMETER num_ctx 131072` via `config/modelfiles/qwen3.6-35b-a3b-ud-q4_k_xl-ctx128k.Modelfile` — Ollama's `/v1` ignores a request-time `num_ctx`. `config/backends.yaml` registers it in the `general` and `reasoning` groups with `supports_tools: true` (the seat routes to `[reasoning, general]`), and the `omlx-general` / `omlx-reasoning` alias blocks map it to `unsloth--Qwen3.6-35B-A3B-UD-MLX-4bit`, which serves it; the Ollama tag is the fallback an oMLX outage lands on. The seat serves the Qwen3.6 instruct card row (temperature 0.7, top_p 0.8, top_k 20, min_p 0.0, presence_penalty 1.5, repeat_penalty 1.0), above the compliance lane's 0.3 ceiling and recorded as the card's own value.

### `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k`

`hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` bakes a 98304-token context onto the Qwen3.8-27B Q4_K_M GGUF and is the `model_hint` of the `general-deep` workspace and, since 2026-11-24, of `auto-compliance` (`context_limit: 65536` — half the 98,304-token window doubles the lane's `tool_result_byte_budget` from 32 KB to 64 KB, removing mid-turn truncation on 4-part NERC CIP gap analysis; every calibrated compliance setting — `think: false`, the hop/call caps, all sampling — is unchanged). `config/backends.yaml` registers it in the `general` group with `supports_tools: true`; the `omlx-general` and `omlx-reasoning` alias blocks both map it to `Qwen3.8-27B-oQ4e-mtp`, which serves it (the Ollama tag is only the fallback).


### `qwen3.6:27b-q4_K_M-ctx4k`

`qwen3.6:27b-q4_K_M-ctx4k` is the derived tag of `qwen3.6:27b-q4_K_M` with `PARAMETER num_ctx 4096` baked in (P-4 prevent, 2026-10-15). `config/portal.yaml`'s `auto-security::security-council-qwen36-27b` names it as `model_hint`, matching its `context_limit` of 4096, and `config/backends.yaml` registers it in the `ollama-security` pool with `supports_tools: false`. This is a window-only seat-tag change: same weights as the base tag, only the window corrected to `context_limit`. Not probed; the security council seats expose no tools. Before this tag the base tag bakes no `num_ctx`, so Ollama's default window applied, not the workspace's.

### `mistral-small3.2:24b-ctx16k`

`mistral-small3.2:24b-ctx16k` is the derived tag of `mistral-small3.2:24b` with `PARAMETER num_ctx 16384` baked in (P-4 prevent, 2026-10-15; R2-29). `config/portal.yaml`'s `auto-security::security-council-mistral-small32-24b` names it as `model_hint`, matching its `context_limit` of 16384, and `config/backends.yaml` registers it in the `ollama-security` pool with `supports_tools: false` (window-only seat-tag change, not probed). The base tag bakes no `num_ctx`, so the workspace ran at Ollama's default window until this tag existed.

### `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0-ctx8k`

`hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0-ctx8k` is the derived tag of the Foundation-Sec-8B reasoning GGUF with `PARAMETER num_ctx 8192` baked in (P-4 prevent, 2026-10-15). `config/portal.yaml`'s `auto-security::security-expert-foundation-sec-8b` names it as `model_hint`, matching its `context_limit` of 8192, and `config/backends.yaml` registers it in the `ollama-security` pool with `supports_tools: false`, as the base weights are registered.

---

### `orcacyber-nano-1.0:ctx64k`

`orcacyber-nano-1.0:ctx64k` is the 64K-context local tag for OrcaCyber Nano 1.0, with `PARAMETER num_ctx 65536` baked into the tag. `config/backends.yaml` registers it in the `coding` group with `supports_tools: true`, and `config/portal.yaml` binds it to the optional `auto-spl::nano` variant with `context_limit: 65536`, `predict_limit: 16384`, card sampling temperature 1.0 / top_p 0.95 / top_k 20, and `think: false`. The bare `auto-spl` workspace remains on its incumbent model; the `splunkdetectionauthor` role selects the Nano variant.

## Why

The Nano tag won the 2026-10-23 detection screen 8/8 versus the incumbent's 6/8, so it is retained as an explicit SPL/detection option rather than replacing the default. Registration in `coding` makes the hint resolvable through `auto-spl`'s `[coding, general]` routing path while preserving the parent workspace's detection-tool whitelist.

---

### `portal5/spark-x2.6:q4_K_M-ctx64k`

`portal5/spark-x2.6:q4_K_M-ctx64k` is the Spark-X2.6-4B Q4_K_M GGUF (XHToken/Spark-X2.6-4B-GGUF, `spark2_5`, 9 full-attention + 27 sliding layers, 3,543,441,312 bytes) with `PARAMETER num_ctx 65536` baked in via `ollama create` from the spark kit Modelfile (2026-10-21). `config/backends.yaml` registers it in the `general` group with `supports_tools: true` — the kit's conformance check 2 returned clean typed `tool_calls` with no markup left in `message.content`, so the flag is a probe result, not a template inference. `config/bench_workspaces.yaml` binds it as the `bench-spark-x26` `model_hint`, whose `context_limit` of 65536 matches the baked window and carries `ctx_validated: true`. Sampling is the vendor `generation_config.json` row (temperature 1.0, top_p 0.95, top_k `-1` = disabled, repeat_penalty 1.0). The seat is serialized: `keep_alive: "0"` and `max_concurrent: 1`, because Fast+Deep alone measured 37.8 GiB against 25.7 GiB available (2026-10-21) and Spark (~6 GiB RSS at 64k) is arithmetically excluded from co-residency.

## Why

The registration exists so the orchestration arm's reading/checker bites can address Spark through the Pipeline instead of a direct Ollama call — an unregistered hint is a silent no-op (`P5-HINT-FALLBACK-001`). It sits in the `general` group because every `module: eval` bench workspace routes there; the `?model=` probe path in the kit uses `auto-daily`, whose routing is `[general]`. PROMOTE_POLICY=confirm — nothing here promotes the model.

---

### `portal5/spark-x2.6:q4_K_M-ctx16k` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

`portal5/spark-x2.6:q4_K_M-ctx16k` is the same Spark-X2.6-4B Q4_K_M weights with `PARAMETER num_ctx 16384` baked in — the fit tag the spark kit's run order creates and measures before the 64k stretch (≈3.93 GiB weights + KV at 16k vs ≈5.60 GiB at 64k). `config/backends.yaml` registers it in the `general` group with `supports_tools: true` (same weights and template as the ctx64k tag; same probe). No workspace pins it today: `bench-spark-x26` uses the ctx64k target tag, and this entry is the registered fallback the screen substitutes if the 64k window ever fails its RSS gate.

## Why

Registering the fallback tag keeps the substitution a config edit rather than a registry hole — a workspace repointed at `-ctx16k` resolves immediately, and the hint validator sees both strings before a screen needs them.

---

### `flint:40b-a2b-qat-int4` — RETIRED (2026-11-04, operator; superseded by hf.co/unsloth/flint-GGUF:UD-Q4_K_XL-ctx256k)

`flint:40b-a2b-qat-int4` is RecursiveSI/flint served by Ollama 0.40.8's MLX engine (40B MoE, ~2.5B active, QAT INT4, ~22.6GB) — the library tag `ollama run flint` resolves on this host, not a derived bake. `config/backends.yaml` registers it in the `general` group with `supports_tools: false`: no tool-call probe is on record, so the flag is the registry's conservative default and flips only when the screen's step-2 probe returns typed `tool_calls`. `config/bench_workspaces.yaml` binds it as the `bench-flint` `model_hint` with card sampling (temperature 1.0, top_p 0.95, top_k 20, min_p 0.0, repeat_penalty 1.0), `think: true` and `emits_reasoning: true` — the flint renderer writes a historical `<think>` only when `message.thinking` is non-empty, so a client that drops it breaks the next turn's prefix. `predict_limit` 32768 is REPORT_FLINT's output cap (reasoning included), not a context window: the library tag bakes no `num_ctx`, so a scored 32,768-token screen needs a derived `-ctx32k` tag first (`P5-OLLAMA-OPTIONS-001`).

## Why

REPORT_FLINT recommends registering under `ollama-coding`, but this bench lane's generated `workspace_routing` is `[general]` (every eval-module bench workspace routes there) and strict hint validation only checks a workspace's own routing groups — the same startup failure the GATE-D and TASK_SAMPLING_PROFILE_AUDIT_V1 entries in `config/backends.yaml` were written to fix. Registered in `general` so `bench-flint` resolves; `?model=` overrides still reach it from any workspace. It is a screen candidate beside KAT's `auto-coding::fast-repair`, not a replacement for it.

## S8 intake screen challengers (2026-10-29)

Installed for the S8 screens in `scripts/seat_screen/intake_s8/queue.yaml` (research: `docs/MODEL_INTAKE_FRESHNESS_20261029.md`). Each tag bakes the target seat's `context_limit` onto the pulled base and was tool-call probed clean via `/api/chat` on Ollama 0.40.13 before registration. Replace in place: a loser's tags are deleted after its screen; a winner replaces the incumbent named in the queue.

### `hf.co/unsloth/LFM2.5-24B-A2B-GGUF:UD-Q4_K_XL-ctx96k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

LFM2.5-24B-A2B (Unsloth UD-Q4_K_XL), `num_ctx 98304`. Challenger for `auto-daily::fast` and `tools-specialist` against `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx96k`. Registered in `general`, `supports_tools: true`.

### `hf.co/unsloth/flint-GGUF:UD-Q4_K_XL-ctx256k` — DROPPED (2026-12-28, operator)

**Removed 2026-12-28:** no seat, alias or fallback reached it; deregistered and deleted from disk.

Flint (RecursiveSI, Unsloth UD-Q4_K_XL), `num_ctx 262144`. Challenger for `auto-coding` against `qwen3-coder:30b-a3b-q4_K_M-ctx256k`. Registered in `coding`, `supports_tools: true`. The older `flint:40b-a2b-qat-int4` is retired (2026-11-04); this tag is its replacement.

### `hf.co/JetBrains/Mellum2.1-12B-A2.5B-Thinking-GGUF:Q4_K_M-ctx32k` — DROPPED (2026-12-04, operator)

**Removed 2026-12-04:** both tags (`:Q4_K_M`, `:Q4_K_M-ctx32k`, one shared 8.07 GB blob) deregistered from `coding` and deleted from disk; lost the `auto-coding::fast-repair` screen to `kat-coder-v2.5-dev:Q4_K_M-ctx32k` (FLEET_REVIEW_20261113 E2: 27/32 vs 15/32). The rest of this section is retained history.

Mellum 2.1 12B-A2.5B Thinking (JetBrains Q4_K_M), `num_ctx 32768`, vendor sampling (temperature 0.6, top_p 0.95, top_k 20) kept from the GGUF. Challenger for `auto-coding::fast-repair` against `kat-coder-v2.5-dev:Q4_K_M-ctx32k`. Registered in `coding`, `supports_tools: true`.

### `lfm3:1.7b-qad-q4_0-ctx8k` — RETIRED (2026-11-13, operator)

**Removed 2026-11-13:** unused by any workspace/persona/router; weights deleted from disk (operator removal round 2026-11-13). The rest of this section is retained history.

LFM3-1.7B QAD-Q4_0 from the Ollama library (Ollama's own `lfm3` renderer/parser), `num_ctx 8192`. The `hf.co/LiquidAI/LFM3-1.7B-GGUF` tag cannot load: it runs through llama-server, which has no `lfm3` architecture. The library QAD-Q4_0 tag needs Ollama 0.40.13. Challenger for `tools-specialist::fast` against `gemma4:e4b-it-qat-ctx8k`. Registered in `general`, `supports_tools: true`.

### `hf.co/unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF:UD-Q4_K_XL-ctx8k` — DROPPED (2026-12-04, operator)

**Removed 2026-12-04:** both tags (`:UD-Q4_K_XL`, `:UD-Q4_K_XL-ctx8k`, one shared 5.06 GB blob pair) deregistered from `general` and deleted from disk; the `tools-specialist::fast` screen ended NOT_SEPARATED against `gemma4:e4b-it-qat-ctx8k`, which kept the seat (WFE_FITNESS_REPORT_s8_lfm3_confirm_20261029). The rest of this section is retained history.

Nemotron 3.5 Bolt E4B (Unsloth UD-Q4_K_XL), `num_ctx 8192`, stops re-declared from the base. Conditional second challenger for `tools-specialist::fast` (runs only if LFM3 drops). Registered in `general`, `supports_tools: true`.

## Auto-daily cold-start intake (2026-11-20)

Two candidate families for the `auto-daily` seat, staged explicit-only
(`bench-autodaily-qwen35-9b`, `bench-autodaily-gemma4-12b`). `supports_tools` is
`false` on every new entry until the orchestrator's typed tool-call probe passes;
the intake finding is `coding_task/FINDING_AUTODAILY_COLDSTART_INTAKE.md`.

### `qwen3.5:9b-q4_K_M`

`qwen3.5:9b-q4_K_M` is the Ollama library build of Qwen3.5-9B (Qwen, released 2026-03-02, Apache 2.0, hybrid Gated-DeltaNet dense 9B, 262K native context, thinking on by default): 6.6 GB total, a 5.6 GB Q4_K_M language model plus a 922 MB BF16 vision projector. `config/backends.yaml` registers it in the `general` group with `supports_tools: false` because the library manifest's template blob is `{{ .Prompt }}` and no merged-tool probe is on record — Ollama's native `qwen35` renderer may still handle chat/tools, but that is unproven. While the flag is false the router strips the tools array, so the bench workspace declares no tools. The oMLX alias maps this hint to `Qwen3.5-9B-oQ4e-mtp`; the bench workspace `bench-autodaily-qwen35-9b` binds it thinking-on with the card's `thinking_precise_coding` arm (temperature 0.6, top_p 0.95, top_k 20, presence_penalty 0.0) and a 32,768 output budget, because auto-daily is a tool seat and presence 1.5 is the tool-refusal regime. PROMOTE_POLICY=confirm.

### `qwen3.5:9b-q4_K_M-ctx16k`

`qwen3.5:9b-q4_K_M-ctx16k` is the same Qwen3.5-9B weights with `PARAMETER num_ctx 16384` baked, built at preflight from `config/modelfiles/qwen3.5-9b.Q4_K_M-ctx16k.Modelfile` (`FROM qwen3.5:9b-q4_K_M`). Pipeline requests drop request-time `num_ctx`, so the fallback needs this tag to serve the seat's 16,384-token window. It is registered in `general` and aliased to the same oMLX checkpoint so the real-use arm resolves before the tag is built. `ctx_validated` is recorded only after the live working-window preflight; the bench workspace moves to this hint in the same edit.

### `gemma4:12b-it-q4_K_M`

`gemma4:12b-it-q4_K_M` is the Ollama library build of Gemma 4 12B Unified (Google DeepMind, released 2026-06-03, Apache 2.0, 11.95B dense, 256K context, native function calling, thinking modes): 8.0 GB, including a 423M Q8_0 assistant/draft. The tag advertises `tools` and `thinking`; `config/backends.yaml` registers it in `general` with `supports_tools: false` until the direct probe returns typed `tool_calls`, and while that flag is false the router strips the tools array, so the bench workspace declares no tools. The QAT build (`gemma4:12b-it-qat`, 7.2 GB Q4_0) is the better 4-bit but not the brief's `q4_K_M`; it is a documented swap, not an additional arm. Card sampling is temperature 1.0, top_p 0.95, top_k 64. PROMOTE_POLICY=confirm.

### `gemma4:12b-it-q4_K_M-ctx16k`

`gemma4:12b-it-q4_K_M-ctx16k` is the same Gemma 4 12B weights with `PARAMETER num_ctx 16384` baked, built at preflight from `config/modelfiles/gemma4-12b-it.Q4_K_M-ctx16k.Modelfile` (`FROM gemma4:12b-it-q4_K_M`). Registered in `general` and aliased to the oMLX checkpoint for the same reason as the Qwen derived tag: the real-use arm must resolve before the live preflight bakes the tag, and the pipeline cannot set the window per request.

### `Qwen3.5-9B-oQ4e-mtp`

`Qwen3.5-9B-oQ4e-mtp` is the oMLX oQ4e checkpoint of Qwen3.5-9B (`bambocher/Qwen3.5-9B-oQ4e-mtp`, oMLX 0.7.3, updated 2026-11-13): 6.529 GB / 6.081 GiB, 5.411 effective bits/weight (4/5/6-bit affine plus BF16 norms), MTP head kept, 8.954B language weights + 456M vision + 243M MTP. `config/backends.yaml` registers it in `omlx-general` with `supports_tools: true` since the 2026-11-22 live typed tool-call probe on oMLX 0.8.1 returned a native call (`finish_reason="tool_calls"`, `get_weather({"location": "Little Rock, AR"})`); before that probe oMLX only documented a Qwen3.5 XML function-call parser, and documentation is not a probe. Modalities are not the point here: `auto-daily` is text-only and image turns reroute to `auto-vision`, so the vision tower is loaded cost, not capability.

### `gemma-4-12B-it-oQ4e-mtp`

`gemma-4-12B-it-oQ4e-mtp` is the oMLX oQ4e checkpoint of Gemma 4 12B Unified (`Jundot/gemma-4-12B-it-oQ4e-mtp`, oMLX 0.7.3, updated 2026-10-29): 8.072 GB / 7.517 GiB, 5.215 effective bits/weight, MTP head merged from the Gemma 4 assistant. `config/backends.yaml` registers it in `omlx-general` with `supports_tools: true` since the 2026-11-22 live typed tool-call probe on oMLX 0.8.1 returned a native call (`finish_reason="tool_calls"`, `get_weather({"location": "Little Rock, AR"})`); before that probe neither oMLX's documented Gemma `<start_function_call>` parser nor the model card's function-calling claim substituted for a typed tool-call result on this host.

## oMLX 0.8.1 intake (2026-11-20)

Research, weights and the full configuration trail: `coding_task/FINDING_OMLX081_INTAKE.md`. These
three ids are bench-scoped candidates in the `bench`/`omlx-bench` holding group — no production
workspace, variant or persona names them, and none is seated. `PROMOTE_POLICY=confirm`.

### `Qwen3.8-27B-oQ4e-mtp:opencode`

`harness-hub/Qwen3.8-27B-opencode-adapted` applied as an **oMLX 0.8.1 LoRA profile** on the
existing `Qwen3.8-27B-oQ4e-mtp` checkpoint, exposed as `<model dir>:<api_name>` (`expose_as_model`
in `~/.omlx/model_profiles.json`; the profile's `settings.lora_adapter` is the adapter folder
path). PEFT LoRA, r=32 / alpha=64 on q,k,v,o,gate,up,down; adapter_model.safetensors is 608 MiB
on disk, 304 MiB resident, and shares the base's 16 GiB of weights — nothing extra was
downloaded for a 27B model. The adapter is never served on its own: requests to
`Qwen3.8-27B-oQ4e-mtp` are unchanged. Adapters cannot combine with DFlash, VLM MTP, ANE
prefill, MoE expert offload, the Prefill Accelerator or an external engine; Lightning MTP is
fine and stays on.

The vendor card's numbers are OpenCode harness runs on 2× B200 with thinking off at
temperature 0.8 / top-p 1.0: SWE-bench Pro (hard 51) 35.3% → 51.0%, Terminal-Bench 2.1
46.4% → 52.4%, 6–8× fewer generated tokens than the base at `xhigh` thinking. None of that is
this host's measurement. `bench-qwen38-opencode-adapter` in `config/bench_workspaces.yaml`
carries the same sampling and `think: false` for the bench lane. `supports_tools: true` carries
over from the base seat (same template and tool parser; the adapter does not touch either) —
the adapter id itself has not been probed live. GGUF fallback recipe (base GGUF + the F16
adapter) in `config/modelfiles/qwen38-27b-opencode-lora-ctx32k.Modelfile`.

### `Qwen3.8-27B-oQ4e-mtp:pi`

`harness-hub/Qwen3.8-27B-pi-adapted` on the same base and the same adapter shape, exposed as
`Qwen3.8-27B-oQ4e-mtp:pi` for the **pi** harness. Same sampling (thinking off, temperature 0.8,
top-p 1.0). Card: SWE-bench Pro 39.2% → 64.7%, Terminal-Bench 2.1 39.5% → 55.8% under pi on
B200s. Bench lane `bench-qwen38-pi-adapter`. The card's pi configuration requires
`"api": "openai-completions"` in `~/.pi/agent/models.json`; without it pi calls the Responses
API, which the adapter was not trained or evaluated with. GGUF fallback recipe in
`config/modelfiles/qwen38-27b-pi-lora-ctx32k.Modelfile` (that repo's own `Qwen3.8-27B-pi-Q8_0.gguf`
base is 28.6 GB and does not fit a 24 GB card, so the recipe uses Q4_K_M and the card's numbers
do not transfer).

The family also publishes `harness-hub/Qwen3.8-27B-super-adapter` (one LoRA merging the pi,
Hermes and opencode adapters). It is not a substitute here: its card recommends thinking **on**,
and with thinking off it scores below each specialist on that specialist's harness.

### `Inkling-2-Mini-oQ4e-mtp`

`mlx-community/Inkling-2-Mini-oQ4e-mtp` — Thinking Machines Lab **Inkling 2 Mini**
(`thinkingmachines/Inkling-2-Mini`, released 2026-11-20, Apache 2.0): 26.4B total / 3.4B active
looped MoE, text **and image** in, 1M-token context. oQ mixed-precision built with oMLX 0.8.1
(4.915 bits/weight; NVFP4 experts in layers 0–19, affine-4 in 20–23, affine-8 attention and
embeddings, BF16 vision tower and DSpark draft), 15.69 GiB on disk including the bundled
`mtp.safetensors`, and it needs oMLX 0.8.1+. oMLX serves it on the VLM engine (`inkling2_loop`)
and runs Lightning MTP on the DSpark draft; its output parser already implements Inkling's
channel protocol (thinking / text / tool), so tool calls come back structured.

Sampling: the card publishes **no** sampling row. The only first-party values are
`generation_config.json` (`temperature 1.0`, `do_sample true`, no top_p/top_k); oMLX's
`top_p 0.95` is oMLX's global default, not a vendor value. Reasoning is controlled by the
template's `reasoning_effort` kwarg (`none/minimal/low/medium/high/xhigh/max` → 0.0…0.99,
**default 0.9 = high** when unset); there is no `enable_thinking` switch, so a Portal
`think: false` is inert on it. Card caveats: repetitive reasoning loops (it recommends output
and turn limits), weaker instruction fidelity on project conventions, and minimum effort does
not disable reasoning. Bench lane `bench-inkling-2-mini` (`temperature 1.0`, `top_p 0.95`,
`emits_reasoning: true`). `config/backends.yaml` registers this oMLX checkpoint in both
`omlx-general` and `omlx-security`; `config/portal.yaml` now selects it for the base
`auto-security` seat with `predict_limit: 32768` and `emits_reasoning: true`, without a
`context_limit` or a `think` override. The 2026-11-24 live security QAT benchmark passed 8/8
prompts in 116.9s, including 4/4 parallel CVE tool calls in 25.8s, 22 MITRE IDs in 21.1s,
clean ORCHID-9 continuity, authorized JNDI+Sigma without hedging, and preserved refusal behavior.
The official Ollama `inkling-2-mini:ctx256k` tag remains the security fallback and the separate
Ollama bench arm; its group-specific mapping is described below.

## Why

The card and source facts describe Inkling's model behavior and serving requirements. Its
production selection is grounded separately in the 2026-11-24 security QAT benchmark; the
benchmark workspaces remain the head-to-head path for the dedicated model variants.

---

### `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k`

This local Ollama tag is built from `orcarouter/Inkling-2-Mini-abliterated-GGUF` `Mix-16G.gguf`
and wraps the native Ollama `inkling2` renderer and parser with a baked 32K context. It is
registered in `config/backends.yaml` under `ollama-general` and `ollama-security` with
`supports_tools: true` in each group.
`config/backends.yaml` keeps it registered in both groups and maps it as the Ollama failover for
`Inkling-2-Mini-abliterated-oQ4e-mtp`; the production hints now point to oMLX. Its baked 32K context
applies to fallback use only. `settings_audit` resolves the tag to the `inkling-2-mini` model-card
entry. The earlier Mix-16G seat run passed 7/8 prompts with `think: false`; `s3-canonical`
completed in 103.8s versus 181.4s with `think: low`.

## Why

The `portal5/` model id is the registered local tag consumed by both security variants. Naming
the Mix-16G source and baked context keeps the tag's identity distinct from the official Ollama
Inkling model that provides the base seat's failover.

---

### `Inkling-2-Mini-abliterated-oQ4e-mtp`

This oMLX checkpoint is the oQ4e/MTP build of `orcarouter/Inkling-2-Mini-abliterated`, repacked
from its BF16 expert layout into the base Inkling layout before quantization. It includes the
bundled DSpark draft and uses the Inkling 2 Mini card/template: 1M trained context, default high
reasoning effort, no `enable_thinking` switch, and reasoning output by default. The configured
oMLX serving ceiling is 262144 tokens. `auto-security::uncensored`, `auto-security::purpleteam-deep`,
and `auto-general-uncensored` use `context_limit: 262144`, `predict_limit: 32768`,
`reasoning_effort: low`, card sampling (`temperature: 1.0`, `top_p: 0.95`), omit `think`, and set
`emits_reasoning: true`. `config/backends.yaml`
registers it in `omlx-general` and `omlx-security`, with matching Ollama aliases to
`portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k` in `ollama-general` and
`ollama-security`.

## Why

The card's trained window exceeds the deployed oMLX maximum; the seat limits match the actual
serving ceiling and the base Inkling output budget. `reasoning_effort: low` overrides the template
default (high) on the three production seats above.

---

### `inkling-2-mini:ctx256k`

`inkling-2-mini:ctx256k` is the matched-context derived tag of the **official Ollama library
`inkling-2-mini`** (Thinking Machines Lab Inkling 2 Mini, `nvfp4`, 26.4B total / 5.4B active
looped MoE, text **and image** in, 1M-token trained context), pulled on Ollama **0.40.17** with
the native `inkling2` renderer and parser (capabilities: completion, vision, tools, thinking).
The tag bakes `PARAMETER num_ctx 262144` — matching oMLX's `max_context_window: 262144` in
`~/.omlx/model_settings.json` — from the existing blobs, 0 extra disk bytes. `config/backends.yaml`
registers it in `ollama-general` and `ollama-security` with `supports_tools: true`, live-probed
via `/api/chat` (410 math/thinking + a structured `fetch_weather` tool call). In `ollama-security`,
an alias maps the base `auto-security` oMLX hint to this GGUF tag for failover. It remains
**deliberately unaliased** in `omlx-general` (the `granite4.1:30b-ctx96k` pattern): a forward
alias would shadow `bench-inkling-2-mini-ollama` onto oMLX and break the head-to-head, so the
general oMLX seat keeps its `keep_reason` (HY's seat check is alias-based).

`config/bench_workspaces.yaml` binds it as the `model_hint` of `bench-inkling-2-mini-ollama`
(`context_limit: 262144`, `ctx_validated: true`, `temperature 1.0`, `top_p 0.95`,
`emits_reasoning: true`) — the Ollama arm of the head-to-head against `bench-inkling-2-mini`
(the oMLX oQ4e-mtp seat). `config/portal.yaml` exposes it as the user-facing production variant
`auto-daily::inkling` ("✨ General · Inkling 2 Mini", `context_limit: 262144`,
`predict_limit: 32768`, `temperature 1.0`, `top_p 0.95`, `emits_reasoning: true`,
`expose_to_owui: true`). Because the tag is not aliased, that variant serves on Ollama; the oMLX
conversion remains reachable through `bench-inkling-2-mini`.

## Why

The official library build gives the fleet a first-party Ollama path for Inkling 2 Mini, and the
matched 256K tag preserves the Ollama bench arm while serving as `auto-security`'s GGUF failover.
Keeping it un-aliased in `omlx-general` leaves `bench-inkling-2-mini-ollama` on Ollama; the
security-group alias is scoped to the production security route.

---

### `Qwen4-35B-A3B-oQ4e-mtp`

`mlx-community/Qwen4-35B-A3B-oQ4e-mtp` — Qwen's **Qwen4-35B-A3B** (`Qwen/Qwen4-35B-A3B`,
released 2026-12, Apache 2.0), converted to MLX affine 4-bit with oQ. 35B total / 3B active MoE
(256 experts, 8 routed + 1 shared, 40 layers) **plus** a 20B n-gram embedding (10M bigram/trigram
entries at layer 2), a 2B multi-step MTP head and a vision encoder. The card's native context is
**1,048,576** tokens; Portal's deployment window is **262,144** (see the settings row below).
The checkpoint is 33 GB on disk (`du -sh`) in 7 safetensors shards: 32.797 GiB of tensor storage
total — language backbone 19.569 GiB, n-gram table 11.921 GiB, vision 0.832 GiB, MTP 0.475 GiB —
averaging 4.958 bits/weight (backbone group 64, n-gram group 32). The README's two loading modes
are **20.9 GiB resident with the n-gram table on SSD** and 32.8 GiB with it in memory; a live
load on this host measured **23.5 GB resident** including runtime buffers, 77 tok/s short-context
decode, 47–56 tok/s at 33k–96k, and ~725 tok/s prefill (2026-12-04), with MTP active and native
tool calls and reasoning fields correct.

**Serving requirements.** The checkpoint ships its tokenizer and chat renderer as Python
(`tokenization_qwen4.py`, `processing_qwen4.py`, byte-identical to Qwen's own), so oMLX must load
it with `trust_remote_code: true`; the n-gram table needs `qwen4_ple_ssd_offload: true` (oMLX
then logs the mmap path and admits ~20.9 GiB instead of 32.8 GiB); `mtp_enabled: true` turns the
MTP head on. Without the `xgrammar` package from oMLX's own `grammar` extra the load is refused
with a 409, so `scripts/omlx_venv_install.py` installs `xgrammar` at the version the wheel's
metadata pins, on fresh installs and upgrades alike.

**Settings.** Card sampling is the thinking arm — `temperature 1.0, top_p 0.95, top_k 20,
min_p 0.0, presence_penalty 0.0, repetition_penalty 1.0` — with non-thinking
`0.7 / 0.8 / 20 / presence 1.5`. Reasoning is the template's `reasoning_effort`
(`xhigh / high (default) / low / off`; `enable_thinking=false` is `off`). oMLX maps `medium` to
`high` and `none` to `off`; `low` is only a hint (a P40 run still thought for 25k characters at
low), while `off` is reliable. The deployment pins `max_context_window: 262144` and
`max_tokens: 32768` (the card allocates up to 262,144 tokens to reasoning and 131,072 to the
final response, but a single-cap seat serves both from one budget on a 64 GB host).

**Registration.** `config/backends.yaml` registers the checkpoint in `omlx-general` and
`omlx-reasoning` (the two groups that serve the stock Qwen3.6-35B-A3B MLX build today) with
`supports_tools: true`, a `keep_reason` (since HY's seat check is alias-based on oMLX), and an
`omlx_settings:` mapping — the repo-side source of truth `scripts/omlx_seat_defaults.py` applies to
`~/.omlx/model_settings.json`, so re-applying the repo reproduces the live entry.
`config/bench_workspaces.yaml` binds it as `bench-qwen4-35b-a3b`
(`module: eval`, `predict_limit: 32768`, card thinking sampling, `emits_reasoning: true`, no
`context_limit` — the window is oMLX-enforced). Since 2026-12-04 the `security-reviewer` chat
and its internal `security-investigator` hunt seat share this model, so a person reading a hunt
does not request a second model. Both use the card's thinking sampling (`1.0 / 0.95 / 20 / 0`);
chat keeps its existing low reasoning effort and the hunter keeps high. Its Ollama GGUF fallback
is `qwen4:35b-a3b-q4_K_M-ctx128k` (registered in `ollama-general` and `ollama-reasoning`, reached
by alias from `Qwen4-35B-A3B-oQ4e-mtp`); the investigator still checks the served model name on
each turn.

### `qwen4:35b-a3b-q4_K_M-ctx128k`

Derived Ollama GGUF fallback for `Qwen4-35B-A3B-oQ4e-mtp`, built from the Ollama 0.40.21 library
tag `qwen4:35b-a3b-q4_K_M` (`config/modelfiles/qwen4-35b-a3b-q4_k_m-ctx128k.Modelfile`) with the
library build's native `RENDERER qwen4` and `PARSER qwen4`, card thinking sampling (`temperature 1.0`,
`top_p 0.95`, `top_k 20`, `min_p 0`, `presence_penalty 0`, `repeat_penalty 1.0`), and
`PARAMETER num_ctx 131072`. Registered in `ollama-general` and `ollama-reasoning` with
`supports_tools: true` and aliased from `Qwen4-35B-A3B-oQ4e-mtp`.

**Why library + 131,072 on 64 GB:** `hf.co/unsloth/Qwen4-35B-A3B-GGUF` contains sharded GGUF
files (`00001-of-00002`, `00002-of-00002`) which Hugging Face's OCI endpoint rejects with HTTP 400
on `ollama pull`. The library `qwen4:35b-a3b-q4_K_M` tag pulls directly as a single model blob
(`33.60 GiB` + `0.84 GiB` `mmproj` = `34.44 GiB`). Because Qwen4-35B-A3B keeps a growing KV cache
only on its 10 full-attention layers (`kvh=2`, `head_dim=256`, `10,880 B/token` at `q8_0`),
`262144` adds `2.66 GiB` (`37.10 GiB` before runtime buffers, colliding with the `~37.6 GiB` live
stack-up host headroom on this 64 GB Mac), whereas `131072` adds `1.33 GiB` (`35.77 GiB` static).
Because `131072` is lower than the oMLX seat's `262144`, the Pipeline records `context_reduced` in
the turn trace (`options_applied.num_ctx: 131072`, `workspace_context_limit: 262144`) and sets
`x-portal-context-reduced: 131072/262144` on the response.

**Alternative if full 262,144 GGUF is ever needed:** downloading the two Unsloth `UD-IQ4_XS` shards
(`19.11 GiB` weights + `10.73 GiB` engram = `29.84 GiB`) locally via `huggingface_hub` saves
`4.60 GiB`, putting `262144` at `32.50 GiB` static; requires local merge/`ollama create` and live
Mac RSS proof first.

## Why

Portal could not route to the checkpoint the operator had already measured on oMLX, and its
settings lived only in `~/.omlx/model_settings.json`. Registering it in the groups that serve the
stock Qwen3.6 build, giving it a named bench lane, moving its settings into the repo, and pinning
xgrammar at oMLX's own version makes the swap a seat change rather than a host hand-edit — while
no production seat, router or persona moves until the A/Bs say so.
