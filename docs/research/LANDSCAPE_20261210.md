# Landscape survey — 2026-12-10

Window: public releases and notes dated **2026-12-06 through 2026-12-10**. Pages were fetched on **2026-12-10**. Every speed below is the publisher's number on the publisher's machine. Nothing here was run on the Portal stack, and no weights were downloaded.

Seat names are the checkpoints and workspace hints in `config/backends.yaml` and `config/portal.yaml` as read at HEAD `20d2c629d`. Personas name a `workspace_model` (for example `config/personas/qwen38coder.yaml` `workspace_model: auto-coding`); they do not pin a checkpoint, so a seat trial does not edit `config/personas/`. "Needs an A/B" means a seated model stays until a live instrument says otherwise. The 64 GB ceiling in `KNOWN_LIMITATIONS.md` ("Models Out of M4 Pro 64 GB Budget") still refuses a MoE whose 4-bit weights exceed 50 GB.

This note does not repeat the 2026-12-05 shortlist except where the status changed. Those trials still sit in their own records: `docs/research/OMLX_085_SEAT_REREAD_20261206.md`, `docs/research/TRIAL_RIPPLE65B_MEMORY_FIRST_20261206.md`, the Inkling coding A/B section of `docs/research/LANDSCAPE_20261205.md`, and `docs/research/SEC_ACE_DEFENSE_TRIAL_20261206.md`.

## What changed since 2026-12-05

| 2026-12-05 item | Status on 2026-12-10 | Call |
| --- | --- | --- |
| Move the host oMLX to 0.8.5 | The re-read note says the host was already on 0.8.5 as of 2026-12-04. A release candidate, **0.8.6rc1**, landed 2026-12-07. Stable 0.8.5 is still what the project tells people to run. | **Keep 0.8.5.** Do not take the rc. See item 1. |
| Register the Ollama Qwen4 GGUF fallback | `config/backends.yaml` already registers `qwen4:35b-a3b-q4_K_M-ctx128k` as the fallback for `Qwen4-35B-A3B-oQ4e-mtp` (the Qwen4 entry's `keep_reason`, around line 929). | **Keep.** Not re-opened. |
| Inkling 2 Mini vs Qwen3.8-27B on `auto-coding` | The protocol is written; the results section is still empty. | **Keep the protocol.** No new card in this window changes the hypothesis. |
| Ripple-65B Preview Q4 memory gate | The 2026-12-06 note says the trial has not run and the weights were not local. No newer Ripple card was opened. | **Keep.** Not re-ranked. |
| Open WebUI 0.13.x ideas | The image pin is already `ARG OPENWEBUI_VERSION=v0.14.0` in `deploy/portal-5/Dockerfile.openwebui` (line 7), and compose names `portal5-open-webui:v0.14.0-hardened` (`deploy/portal-5/docker-compose.yml` line 240). 0.14.0 shipped 2026-12-07. No 0.14.1 was found. | **Already pinned.** Do not bump again on this note. |
| Splash through 1.7.5 | Stable **1.7.6** (2026-12-04, before this window), **1.7.7** (2026-12-05), **1.7.8** (2026-12-07) and **1.8.0** (2026-12-09) added Qwen4. Splash is still not a backend type: `config/backends.yaml` has no `splash` group, and `portal/platform/inference/` does not speak to it. | **Ignore as a seat engine.** The weekly updater may install the CLI; that does not move a seat. |

## Design this survey keeps

The weekly engine job installs the newest **stable** Ollama, oMLX and Splash release and rolls back when the contract fails (`scripts/engine_autoupdate.py` lines 1–39). Release candidates are excluded on purpose (`scripts/check_updates.py` `_release_gap`, lines 241–249). That filter stays. A five-day rc with an open tool-call bug is not a reason to widen it.

Seated models stay. The new evidence is speed of the same Qwen4 checkpoint, not a quality table that would move `security-reviewer`, `security-investigator` or `auto-coding`.

## Ranked shortlist

Zero **adopt**. Four **trial**. The rest of the window is **ignore**.

### 1. trial — oMLX 0.8.6 only after it is stable and the tool-call fix is in it, then DFlash on the hunt seat

- **Dated:** [oMLX 0.8.6rc1](https://github.com/jundot/omlx/releases/tag/v0.8.6rc1), released 2026-12-07 by jundot. The note says to stay on 0.8.5 if a stable build is required. No stable 0.8.6 tag was the latest release when that page was fetched.
- **What it adds for a seated model:** DFlash for `Qwen4-35B-A3B` with draft `RadixArk/Qwen4-35B-A3B-Dflash2`. Vendor table (oQ4e, temperature 1.0, top_p 0.95, top_k 20, 512 output tokens, total tok/s, mean of the 2 fastest of 3 runs): 2 requests on an M3 Ultra, 245.7 tok/s with 0.8.5 Lightning MTP versus 354.4 with DFlash (+44%); one request, 199.1 versus 258.7 (+30%). The same notes claim up to +20% for Lightning MTP itself when two 16K Qwen4 requests run together (M3 Ultra, 164.2 to 197.7 tok/s). Inkling 2 Mini concurrent decode is listed at +3% to +6% on M3 Ultra and M5 Ultra. Kimi K3.1 Pro is new in the same rc and does not fit this host (`KNOWN_LIMITATIONS.md` refused-model table).
- **Why it is not this week's install:** [jundot/omlx#6233](https://github.com/jundot/omlx/issues/6233), activity from 2026-12-08, says the naked-call recovery treats a quoted `<function=...>` in prose as a real call, holds the rest of the stream, and drops it (`incomplete_tool_call`). A fix is proposed as PR #6236 (label `has-pr` on 2026-12-09). The rc was cut on 2026-12-07, so that fix is not in 0.8.6rc1. The hunt and coding seats live on tool calls. The repo also refuses an oMLX upgrade whose `scripts/omlx/tool_choice_required_<ver>.patch` does not apply (`scripts/engine_autoupdate.py` lines 15–18). There is a patch for 0.8.5, not for 0.8.6.
- **File:** when a stable build contains the #6233 fix, `scripts/engine_autoupdate.py` already installs it. Turning DFlash on for the hunt seat is `dflash_enabled` / `dflash_draft_model` on the `Qwen4-35B-A3B-oQ4e-mtp` `omlx_settings` block in `config/backends.yaml` (the keys the coding DFlash probe already uses, `scripts/dflash_ab.py` line 62). Draft id from the release note: `RadixArk/Qwen4-35B-A3B-Dflash2`. Failure: a tool call that parses on 0.8.5 comes back as text, or a long hunt OOMs. Vendor tok/s on an M3 Ultra is not the instrument.
- **Call:** **trial** after the stable tag. **Ignore** the rc and Kimi K3.1 Pro.

### 2. trial — confirm the seated Qwen4 MTP head is the 2026-12-07 head before any re-pull

- **Dated:** Qwen replaced the MTP module and left the main weights alone. Unsloth's pinned discussion links the Hub commit [`e45bb952`](https://huggingface.co/Qwen/Qwen4-35B-A3B/commit/e45bb9529f2e6c3f4c2c91984926a3e1619f296d) and says only shard 1's MTP changed ([discussion #66](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/discussions/66), opened about three days before this fetch). Their table, machine not named in that post:

  | MTP | Acceptance (draft 1 / 2 / 3) | Mean accepted length | Tokens/s | Speedup |
  | --- | --- | --- | --- | --- |
  | Previous, built in | 0.87 / 0.49 / 0.16 | 2.51 | 192.1 | 1.31x |
  | Updated, built in | 0.85 / 0.68 / 0.54 | 3.07 | 220.8 | 1.51x |
  | Updated, separate Q8_0 drafter | 0.85 / 0.68 / 0.55 | 3.07 | 237.9 | 1.63x |

  The same thread records a user on an RTX 3090 who verified the new headers and saw no speed change, and another who saw `<think` / `<function=` spill into replies after moving to the new UD-Q6_K_XL. The graft script (`MTP/README.md` in that repo, Apache-2.0) checks SHA-256 so only the MTP bytes move. Those are GGUF/llama.cpp reports, not oMLX.
- **Seat:** `security-reviewer` and `security-investigator` pin `Qwen4-35B-A3B-oQ4e-mtp` (`config/portal.yaml` model hints at lines 2946 and 2992). The MLX card fetched for [mlx-community/Qwen4-35B-A3B-oQ4e-mtp](https://huggingface.co/mlx-community/Qwen4-35B-A3B-oQ4e-mtp) still describes an oMLX 0.8.5 quant and does not say the MTP tensors were rebuilt after `e45bb952`. A file-tree view showed a later commit without a message that names the MTP head. Do not re-pull on that.
- **File:** the seat id in `config/backends.yaml` (the `Qwen4-35B-A3B-oQ4e-mtp` entry, around line 927) stays. A confirmed rebuild is a re-download of that same id, then one line in that entry's comment recording the Hub revision. The Ollama library tag is a separate question: Unsloth's GGUF is not `qwen4:35b-a3b-q4_K_M-ctx128k`. Failure: the new head changes tool-call text (the spill report above) or acceptance does not move on oMLX. Quality is claimed unchanged because the main weights did not change; that claim is Qwen's, via Unsloth, and is not a Portal measurement.
- **Call:** **trial** as a revision check, then a speed re-read of the same seat. Not a model swap.

### 3. trial — Ollama 0.40.22 once it is no longer a pre-release

- **Dated:** [v0.40.22-rc1](https://github.com/ollama/ollama/releases/tag/v0.40.22-rc1), tagged as a pre-release. The release workflow run that published it completed 2026-12-08; the notes list four changes since 0.40.21 (2026-12-04, already in the previous survey): Qwen4 renderers advertise only that model's reasoning-effort levels ([#20178](https://github.com/ollama/ollama/pull/20178)), Inkling 2 Mini is faster on Metal ([#20127](https://github.com/ollama/ollama/pull/20127)), the MLX runner persists inactive conversation caches ([#19745](https://github.com/ollama/ollama/pull/19745)), and EmbeddingGemma 2 images get a 280-token budget ([#20157](https://github.com/ollama/ollama/pull/20157)). No tok/s figure is in the notes. llama.cpp is not bumped in this rc (0.40.21 moved it to b12973).
- **Why it matters here:** Qwen4 seats set `chat_template_kwargs.reasoning_effort` (`config/backends.yaml` around line 940, investigator `high`). A renderer that drops an effort the seat sends is a contract failure, not a speed win. EmbeddingGemma 2 is the platform embedder on `:8946` (`config/portal.yaml` `host_jobs`, `com.portal5.eg2-embedding`). The image-budget bullet is the Ollama engine's own EmbeddingGemma path, not that host job, unless a later check shows the host job shells out to Ollama.
- **File:** `scripts/engine_autoupdate.py` already installs the stable tag and runs `scripts/engine_contract_check.py`. No edit until the tag is stable. Failure: the contract's Qwen4 `tool_choice: required` probe fails, or a seat that asks for `high` is served with the effort stripped.
- **Call:** **trial** by letting the existing weekly job take the stable tag. **Ignore** the rc.

### 4. trial — Inkling OpenCode adapter beside the seated Qwen3.8 `:opencode` profile, as an A/B

- **Dated:** [harness-hub/Inkling-2-Mini-opencode-adapted-GGUF](https://huggingface.co/harness-hub/Inkling-2-Mini-opencode-adapted-GGUF), card fetched this window, Apache-2.0. It is a LoRA (13.4M parameters, F16 GGUF, about 26.8 MB) on `thinkingmachines/Inkling-2-Mini`, converted with llama.cpp `convert_lora_to_gguf.py`. The card says the GGUF itself has not been re-evaluated and points at the adapter card for results. A 2026-12-08 write-up lists six harness adapters (Pi, Hermes, Codex, Oh My Pi, OpenCode, DeepSeek Harness) and says each was evaluated only in the harness it was trained in ([Data Phoenix](https://dataphoenix.info/news/hugging-face-inkling-2-mini-coding-harness-adapters)). The Pi and Hermes adapters were already on the 2026-12-05 list. OpenCode is the new name relative to that list.
- **Seat it would sit next to, not replace:** `Qwen3.8-27B-oQ4e-mtp:opencode` is an exposed oMLX profile on the coding checkpoint (`config/backends.yaml` lines 880–888). `auto-coding` itself stays on `Qwen3.8-27B-oQ4e-mtp`. The Inkling base is already registered as `Inkling-2-Mini-oQ4e-mtp` (line 898). An adapter is a second profile, the same shape as the Qwen3.8 `:opencode` / `:pi` ids, and it needs a live tool-call probe before `supports_tools` is copied from the base. The 2026-12-05 coding A/B (base Inkling vs Qwen3.8, no adapter) is a different question and stays unfinished.
- **File:** `config/backends.yaml`, a new profile id next to the existing `:opencode` entry, only after the base-Inkling coding A/B has a receipt. Failure: the adapter was trained for an OpenCode build the operator is not running, or tool calls come back as text. A third-party "3 of 8 apps to 5 of 8" Pi anecdote is not this instrument.
- **Call:** **trial** after item 3 of the 2026-12-05 list has a result. Not a seat change.

## Looked at, and left alone

- **llama.cpp b12973 → b13132** (daily builds through 2026-12-09, [builder index](https://github.com/hybridgroup/llama-cpp-builder/releases)). The commits opened in this pass are kernel tweaks (Vulkan expert selection, CPU matmul chunking). Ollama's pin moves when Ollama's stable release moves. **Ignore** as a Portal change. File would be inert.
- **mlx-lm.** Qwen4 MoE is still open PRs [#2140](https://github.com/ml-explore/mlx-lm/pull/2140) and [#2141](https://github.com/ml-explore/mlx-lm/pull/2141) as of 2026-12-09 (a downstream job was still waiting on the merge). PyPI `mlx-lm` does not load `qwen4_moe`. Day-to-day Qwen4 stays on oMLX. **Ignore.**
- **Splash 1.8.0** ([release](https://github.com/incoai/splash/releases/tag/1.8.0), 2026-12-09). Vendor, 48 GB M5 Pro, replay of 33 Qwen4 UD-Q4_K_M agent turns: greedy decode 16.5% faster than 1.7.8 on 31 of 33 turns with their DFlash2 draft. Same notes: NVFP4 KV holds 4.21M token slots in a 27.5 GB budget versus 2.46M for INT8, on a 64 GB M5 Pro, decode matching INT8 at 4K. Useful as a comparison point for the Inkling affine8 KV setting already recorded in `config/backends.yaml` (lines 901–916). It does not become a third inference engine in this repo. **Ignore** for seats. `scripts/engine_autoupdate.py` may still move the Splash CLI; that path is already the stable-only updater.
- **Open WebUI 0.14.0** ([changelog](https://github.com/open-webui/open-webui/releases/tag/v0.14.0), 2026-12-07): teams, programmable automations, a database migration, and a security-fix paragraph whose CVE list was withheld pending assignment. The hardened image is already built from that tag. Automations and teams are upstream UI behaviour, not a Pipeline change. **Ignore** beyond the pin that is already in `deploy/portal-5/Dockerfile.openwebui`.
- **MCP.** No new server in this window replaces a fleet entry in `config/portal.yaml` `mcp_fleet`. The protocol's next scheduled spec is March 2027 ([release-cadence post](https://blog.modelcontextprotocol.io/), the cadence note is dated 2026-11-10 and is outside this window). **Ignore.**
- **Docling 2.157.0** ([release](https://github.com/docling-project/docling/releases/tag/v2.157.0), 2026-12-08): form-field classifier, wikitext XML, elapsed-time number formats in xlsx, multi-level chart categories. `pyproject.toml` line 130 already allows `docling>=2.156.0`. The documents path that uses it is `portal/modules/research/tools/rag_mcp.py` (`DocumentConverter`) and `portal/platform/retrieval/chunking.py` (`HybridChunker`). None of the 2.157.0 bullets is the compliance-corpus extractor gap. **Ignore** for this sweep.
- **Image, video, music, speech.** MFLUX already routes `flux3-klein` (`portal/modules/media/tools/mflux_mcp.py` lines 9–10; admission weight `mflux:flux3-klein` 23.0 GB in `portal/modules/media/tools/_admission.py` line 45). FLUX 3.1 Video on 2026-12-09 is a BFL API launch ([release notes](https://docs.bfl.ml/release-notes)), not an MLX weight. `ltx-2-mlx` latest tag fetched is still **0.18.0** (2026-10-22, [releases](https://github.com/dgrauet/ltx-2-mlx/releases)). No ACE-Step or Parakeet release in this window was opened that would change `:8912`, `:8918` or `:8924`. **Ignore.**
- **Compliance and security catalogues.** Assessment export is already OSCAL 1.2.3 (`portal/modules/compliance/core/oscal_export.py` line 12). No NERC implementation-plan date that would close `T3-COMPLIANCE-REG-001` was opened. No newer Foundation-Sec weight was found. Sec-ACE stays the separate trial note. **Ignore** as new items.
- **Models that do not fit, or that are not seats.** Kimi K3.1 Pro (oMLX 0.8.6rc1 cluster feature). Qwen4-Max was not found as open weights. Looped-Qwen4 (a 24 MB loop adapter on the same base, described in Splash 1.7.7) is a research toggle, not a catalogue model. **Ignore.**

## Sources not used as proof

- Community tok/s roundups (ModelFit, libre-software, RigBase, YouTube) were not used for a number. Where one was opened, it only pointed at a primary page that was then fetched.
- The Unsloth acceptance table does not name its GPU in the post itself. A later comment in the same thread reports no speed change on an RTX 3090. Both stay vendor-or-user reports.
- No claim about tokens per second on this Mac.
