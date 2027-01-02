# live/qat — Portal 5 Unified UAT & QAT Suite

A self-contained, reusable Quality & User Acceptance Testing package for
Portal 5's full architecture: Ollama + oMLX, MLX-native media, ARM64 CAD,
Obscura `browser-mcp`, native Open WebUI tool flow, Compliance UAT
(`C01–C08`), Security Analyst UAT (`S01–S06`), and Orchestration ARM coding
lanes. It replaced the legacy `tests/uat/` + `tests/acceptance/` suites, which
are retired (zero imports from them).

## Run it

```bash
# 1. Plan only — live discovery from config/portal.yaml + workspaces presets +
#    scripts/uat_owui_questions.yaml, zero network/GPU. Check this first after
#    any config or model change.
uv run --extra dev python -m live.qat --dry-run

# 2. Full unified top-to-bottom run in model-makeup order (S0→S9, default)
#    with residency-checked eviction gates between sections so models load once:
uv run --extra dev python -m live.qat

# Run specific model-makeup sections (zero-thrash slices)
uv run --extra dev python -m live.qat --section S0             # zero-LLM preflight + hardening + offline ARM rig
uv run --extra dev python -m live.qat --section S1             # shared oMLX anchor (Security Analyst S01–S06)
uv run --extra dev python -m live.qat --section S2,S3          # Qwen3.8 + Qwen3.6 (Compliance C01–C08, Coding, SPL)
uv run --extra dev python -m live.qat --section S8             # Vision + heavy MLX media (isolated pass)
uv run --extra dev python -m live.qat --section S9             # Cross-model auto routing + live Orchestration ARM

# Legacy stage-ordered selectors still work via --order stage
uv run --extra dev python -m live.qat --order stage --stage 2 --phase media_heavy
uv run --extra dev python -m live.qat --scenario u5-C02_cip005_ira_mfa_mixed --api-only
uv run --extra dev python -m live.qat --browser-only           # only the Playwright UI layer
uv run --extra dev python -m live.qat --stage 4 --emit-worksheets   # rubric worksheets for the operator
uv run --extra dev python -m live.qat --stage 4 --ingest-worksheets # validate + freeze filled worksheets
uv run --extra dev python -m live.qat --stage uat              # human-grade OWUI + Compliance/Security/ARM UAT
uv run --extra dev python -m live.qat --stage 5                # same as --stage uat

# Re-runs
uv run --extra dev python -m live.qat --append       results/qat/release_1_0_<ts>
uv run --extra dev python -m live.qat --rerun-failed results/qat/release_1_0_<ts>

# Chat hygiene
uv run --extra dev python -m live.qat --cleanup-chats          # delete test chats (default: archive)

# Release gate: also fail on any unannotated SKIP/WARN, not just FAIL/BLOCKED
uv run --extra dev python -m live.qat --cutover
```

Exit code 1 when any scenario FAILs or the inter-section gate BLOCKs; with `--cutover`,
also when any SKIP or WARN lacks a scenario note explaining why that outcome is expected.
The report's "Cutover blockers" table lists them either way.

## What a PASS means (graded vs smoke)

A row is **quality-graded** when a content claim (`scenarios.content_claim`), a validated
artifact, an adversarial refusal, or a continuity marker decides the answer. A Stage 4
**intent-only** row asks an ordinary request whose outcome cannot be read from the reply or
its artifacts, and still checks that its expected tool completed; its answer is unread, so it
is reported separately and does not count as answer quality. Stage 4 tools rows whose outcome
can be read — a 10 mm CAD cube and its files, the arithmetic result, a Word report, a
transcript, a generated PNG — are graded on that delivery. The tool that produced it stays
in `tool_telemetry`. **Smoke** rows prove the turn reached the right serving model with clean
output. Direct tool-name probes are **plumbing-only** and stay outside the acceptance verdict.
`QAT_REPORT.md` and the CLI summary show these proof types separately. Smoke and intent-only
failures still block cutover. The operator worksheets (`--emit-worksheets` /
`--ingest-worksheets`) are the only thing that grades a smoke row.

Scenarios that name `expected_tools` FAIL unless the tool call actually completes —
`tool_telemetry.missing_expected_tools` is enforced, not just recorded. Outcome-graded Stage 4
rows leave `expected_tools` empty so a sanctioned alternate tool is telemetry, not the verdict.

## Unified Model-Makeup Sections (`--order model`, default)

To prevent GPU/unified-memory thrashing, the default execution order groups
scenarios across all stages (0–5) by their resolved backend model family in
`live/qat/model_sections.py`. Each model loads once, drains all smoke, tool,
persona, adaptive, and human-grade UAT checks, and is cleanly evicted at the
section boundary:

| Section | Model Makeup | Covered Product Areas |
|---|---|---|
| `S0` | *None (0 GB LLM)* | Preflight, exposure-gap audit, Stage 1 hardening, Obscura SSRF/redaction, MCP fleet health, Playwright UI roster, **Orchestration ARM offline rig** (`s0-arm-offline-rig`). |
| `S1` | `Qwen4-35B-A3B-oQ4e-mtp` *(oMLX)* | Shared oMLX anchor: `security-reviewer` + `security-investigator` (**Security Analyst UAT `S01–S06`** + Casefile receipts + `review_queue`). |
| `S2` | `Qwen3.8-27B` *(Ollama + oMLX)* | `auto-compliance` (**Compliance UAT `C01–C03, C05–C06, C08`** + OSCAL), `auto-coding`, `auto-daily::deep`, `ai-council`, `auto-spl`, `auto-coding::heavy`. |
| `S3` | `Qwen3.6-35B-A3B` *(Ollama)* | `auto-compliance::reading` (**Compliance UAT `C04, C07`** reading provenance & quotes), `auto-daily::fast`, `tools-specialist`, `auto-research::data`. |
| `S4` | `Gemma 4` *(26B/31B/12B/E4B + oMLX)* | `auto-documents` (Office DOCX/XLSX/PPTX/PDF), `auto-daily::gemma-fast`, `hunt-reasoning`, `auto-council`, `auto-audio` (STT/TTS). |
| `S5` | Daily / Research / Reasoning | `Nemotron-3.5-Lightning` (`auto-daily`, memory, Jarvis), `Nex-N2-mini` (`auto-research`, RAG), `K2-Horizon`, `glm-4.7-flash` (`auto-reasoning::math`). |
| `S6` | Coding / CAD | `qwen3-coder:30b-a3b` (`auto-coding::cad` with geometry checks) and coding specialist variants. |
| `S7` | Security Fleet & Uncensored | `Inkling-2-Mini` (std + abliterated), `granite4.1`, `qwen3.5-abliterated`, `supergemma4`, `Foundation-Sec-8B`, `mistral-small3.2`, `LFM2.5`. |
| `S8` | Vision & Heavy MLX Media *(isolated last)* | `qwen3-vl:32b` (`auto-vision`), `Qwen3.5-9B` + native MLX image/music/video (`:8918/:8933/:8935`) so media weights never fragment RAM for earlier LLM sections. |
| `S9` | Cross-Model & Orchestration ARM Live | `auto` multi-lane routing checks + **live Orchestration ARM** coding-lane wiring (`s9-arm-live-wiring`). |

## Stages (legacy `--order stage` view)

| Stage | What | Source |
|---|---|---|
| 0 | Ground truth: execute_preflight + retired-alias guard, routing baseline, `portal trace` (host/containers/pins/engines/platform), exposure-gap audit, lab_ready, security-sweep freshness | `preflight.py` |
| 1 | Hardening: `/health/all`, `/metrics` power+energy gauges, auth rejection, `bench-*` concurrency=1, negative probes (empty/oversized/invalid-slug/malformed-JSON — never 500), Obscura browser-mcp health + tools + SSRF blocklist + sensitive-field redaction | `hardening.py` |
| 2 | Phased E2E web journeys across all OWUI workspaces (7 phases + compliance smoke) | `scenarios.py` |
| 3 | Security, Hunt & adversarial: canonical `auto-security::<variant>`, Splunk Hunt (botsv1), MITRE/VulnIntel/ICS/OT/NetForensics MCPs, prompt-injection + refusal-preservation, lab-exec (gated on Stage 0 lab_ready) | `scenarios.py` |
| 4 | Adaptive deep multi-turn + rubric challenges per workspace contract; operator scores 1–5 via worksheets | `scenarios.py` |
| 5 | Human-grade OWUI acceptance: auto routing, persona contracts, sandbox, Office artifacts, media fidelity, read-back, memory, hunt, compliance and CAD | `uat_behavioral.py` |

Between phases `gate.py` runs the inter-phase gate: Pipeline `/health` with
`backends_checked=true`, Ollama + oMLX 0.8.1 health with **residency-checked
eviction** (never unload a cold model — oMLX answers HTTP 400 for those),
`vm_stat` memory guard (<80% used, nothing resident, 600 s cap), and the
retained MLX media services (`:8918/:8933/:8935`) reported as memory-pressure
sources only — never killed.

## Compliance, Security & Orchestration UAT

Compliance (`docs/COMPLIANCE_UAT_HANDOFF.md`, handed off 2026-12-13) and
Security Analyst (`docs/SECURITY_UAT_HANDOFF.md`, approved for UAT 2026-12-20)
are first-class unified UAT scenarios (`u5-C01..C08` and `u5-S01..S06`), loaded
directly from `scripts/uat_owui_questions.yaml`. Orchestration ARM coding-lane
acceptance (`scripts/orchestration_acceptance.py`) runs its offline fake-pipeline
rig in `S0` (`s0-arm-offline-rig`) and its live happy-path wiring check in `S9`
(`s9-arm-live-wiring`).

## Browser UI layer

`browser_ui.py` drives Open WebUI on :8080 with Playwright (login, release
overlay dismissal, workspace roster check, real UI turn with stop-circle
completion, `<details>` toggle, file upload hook, screenshots, console error
capture). Playwright is a **lazy import**: without it, `live.qat` still
imports and runs, and browser scenarios report `SKIP` with an actionable
note. Portal's tool-side browser automation is Obscura (`browser-mcp` :8923),
tested live in Stage 1.

## Outputs

`results/qat/release_1_0_<ts>/`

- `results.jsonl` — one row per scenario (status, defect class, chat id,
  served model, backend, artifacts, evidence)
- `QAT_REPORT.md` — capability-by-capability acceptance matrix, exposure
  gaps, categorized defects (PRODUCT_BUG / UX_RENDER_GAP / MODEL_QUALITY_GAP /
  INFRA_ENV_GAP), annotations
- `review.html` — operator [GATE] sign-off packet: per-scenario verdict
  selects, exportable verdicts JSON, screenshot gallery
- `worksheets/` + `worksheets_frozen.json` — Stage 4 rubric worksheets

## Configuration

Named `.env` keys only (never `source .env`): `OPENWEBUI_URL`,
`PIPELINE_URL`, `PIPELINE_API_KEY`, `OPENWEBUI_ADMIN_EMAIL`,
`OPENWEBUI_ADMIN_PASSWORD`, `OLLAMA_URL`, `OMLX_URL`, `OMLX_API_KEY`,
`AI_OUTPUT_DIR`, `PORTAL_ARM_APPROVAL_TTL_SECONDS`.

Counts and rosters are discovered at run time from `config/portal.yaml`,
`imports/openwebui/workspaces/workspaces_all.json`, `config/personas/*.yaml`
and `config/backends.yaml`. Nothing is hardcoded.

Stage 5 checks successful tool spans, multi-turn behavior, trace routes, and
artifact contents (Office structure, image variance, video duration and frames,
WAV duration and RMS, and CAD geometry). The STT fixture has no gold transcript,
so its row is `WARN` until an operator compares the output with playback. See
[`docs/USER_VALIDATION_GUIDE.md`](../../docs/USER_VALIDATION_GUIDE.md) for the
catalog, acceptance criteria, and live-run order.

Landed changes are checked live per day through `scripts/qat_landings.py`; see
[`docs/QAT_LANDING_CHECKS.md`](../../docs/QAT_LANDING_CHECKS.md).
