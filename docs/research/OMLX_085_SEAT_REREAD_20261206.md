# oMLX 0.8.5 — seated Qwen4 and Qwen3.8 re-read (trial frame, 2026-12-06)

Shortlist item 1 of `docs/research/LANDSCAPE_20261205.md`: *Move the host oMLX to 0.8.5
and re-read the seated Qwen4 and Qwen3.8 paths.* Failure being tested: tool calls that
parsed on the previous build come back as text, or a long hunt OOMs where it previously
finished.

## 1. Status when this note was written (passive reads, no engine contact)

**The move already happened.** The host serves oMLX 0.8.5, updated 2026-12-04.

- `~/.portal5/engine_contract.json`: `omlx` `version: "0.8.5"`, `ok: true`, verified
  `2026-12-04T22:00:40Z` — the engine contract (delivery probes, gemma4 native tool parse,
  `tool_choice: required`) passed on 0.8.5.
- `~/omlx-live/venv/lib/python3.13/site-packages/omlx-0.8.5.dist-info` — the serving
  venv's installed wheel is 0.8.5.
- `~/.portal5/engine_update.json` history: `0.8.4 → 0.8.5` first attempt rolled back
  (`contract_rc 2`, 2026-12-04T08:12Z — contract could not run), second attempt
  `contract_rc 0` with detail *"patch step had deleted tool_choice.py; restored by hand,
  contract passed"* (2026-12-04T08:20Z). The updater's forced `tool_choice` patch for
  0.8.5 (`scripts/omlx/tool_choice_required_0.8.5.patch`, commits `4a1afeaac` +
  `371467ae9`) was carried over and its forced-call path was live-proven on Qwen4 and
  Qwen3.6 that day per the commit message.

So what remains of the shortlist item is the **re-read of the two seats** — the measured
before/after. The 0.8.4-era "before" numbers below are repo-recorded evidence, not a
re-run; a strict same-host A/B is protocol B in §4.

## 2. Code walk (required map — pipeline first)

**Routing / engines / fallback**

- `config/backends.yaml` — the seats and their fallback edges:
  - Qwen4-35B-A3B-oQ4e-mtp: declared in `omlx-general` (line 927) and `omlx-reasoning`
    (line 1076), both with full `omlx_settings` (`trust_remote_code: true`,
    `qwen4_ple_ssd_offload: true`, `mtp_enabled: true`, `max_context_window: 262144`,
    card sampling). GGUF twin `qwen4:35b-a3b-q4_K_M-ctx128k` registered in
    `ollama-general` (line 351) / `ollama-reasoning` (line 606) with reverse aliases
    (lines 355, 606) — the fallback twin shortlist item 2 asked for already exists
    (commit `f77d163fe`).
  - Qwen3.8-27B-oQ4e-mtp: `omlx-coding` (746), `omlx-general` (855), `omlx-reasoning`
    (1040), plus the `:opencode` / `:pi` LoRA profile ids (880, 889). Every declared
    entry carries the P5-OMLX-QWEN38-MTP-001 parity tier
    `reasoning_effort_default: medium`. Ollama fallback
    `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` reaches it via aliases (781, 786,
    996, 998, 1099, 1103).
  - `security-reviewer` / `security-investigator` both pin `Qwen4-35B-A3B-oQ4e-mtp`
    (`config/portal.yaml` lines 2857, 2897; `docs/HOWTO.md` lines 182-183). `auto-coding`
    pins the ctx96k GGUF hint (portal.yaml 1241) that the `omlx-coding` alias resolves
    to the MTP checkpoint (backends.yaml 786).
- `portal/platform/inference/router/validation.py::_inject_omlx_options` (line 659) —
  what Portal sends to oMLX: sampling keys, `repetition_penalty` rename,
  think → `chat_template_kwargs.enable_thinking`, per-model `reasoning_effort` parity
  tier at lowest precedence. Version-agnostic; nothing pins an engine version.
- `portal/platform/inference/cluster_backends.py` — `type: omlx` health via `/v1/models`,
  alias resolution, priority ordering; `router/capacity_fallback.py` +
  `router/no_answer.py` handle oMLX capacity recovery. Nothing version-coupled.
- `portal/platform/inference/router/backend_introspect.py::model_still_running` —
  oMLX semantics "reachable ⇒ busy" (degraded by design until the admin API); unchanged
  by the engine bump.
- `portal/platform/inference/router/lifespan.py::_warmup_auto_model` — oMLX warmup is a
  `/v1/chat/completions` call; unaffected.

**Memory / load guard (the OOM half of the failure mode)**

- `portal/platform/inference/load_guard.py` reads these oMLX `/api/status` fields:
  `final_ceiling` (573, 633, 1293…), `current_model_memory` (1228, 1235…),
  `engine_pool` model states with `is_loading` (1274, 1429, 1451…), `models_loading`
  (1475), and `memory.prefill_safe_zone_ratio` / `memory.memory_guard_tier` (168, 207).
  A 0.8.5 rename of any of these would make the guard fail open and log loudly rather
  than crash — the receipt is that the Model Management gauges
  (`portal5_load_guard_headroom_bytes`, `portal5_load_guard_ceiling_bytes`) keep moving
  and `portal5_load_guard_refusals_total` stays quiet in normal traffic.
- Qwen4 memory shape: 20.9 GiB resident with the n-gram table on SSD (`qwen4_ple_ssd_offload`),
  32.8 GiB without (backends.yaml comment, 2026-12-04). A long hunt at `context_limit`
  262144 exercises prefill-safe-zone admission (`OMLX_PREFILL_SAFE_ZONE_RATIO`) and the
  2026-11-24 lesson that launch.sh must propagate the engine's memory-guard vars into
  the pipeline container (CLAUDE.md rule 15) — both unchanged by this trial.

**Engine install / update machinery (what the move used)**

- `scripts/engine_autoupdate.py` — oMLX upgrades install GitHub release wheels into a
  staged copy of `~/omlx-live/venv` (`scripts/omlx_venv_install.py`: `stage_venv_upgrade`
  → `install_release_wheel` → grammar extra → `activate_venv`), restart
  `com.portal5.omlx` via launchctl, re-apply the per-version forced `tool_choice` patch,
  wait out the macOS data01 approval, run `scripts/engine_contract_check.py`, and roll
  back on contract failure. The 0.8.5 patch already existed and applied.
- `scripts/engine_contract_check.py` — the live receipt for "values Portal sends reach
  the model" after any engine change. Probe models come from `config/engine_contract.yaml`
  (omlx: `huihui-ai--Huihui-Qwen3.5-9B-abliterated-mlx-4bit`, `gemma-4-26b-a4b-it-QAT-4bit`)
  — it passed on 0.8.5 but does **not** probe the seated Qwen4 / Qwen3.8 checkpoints, so
  the seat re-read needs its own run (§4).
- `scripts/omlx_seat_defaults.py` — applies `config/backends.yaml` `omlx_settings` to the
  host `~/.omlx/model_settings.json` (run by sync-config); the repo-side source of truth
  for Qwen4's `trust_remote_code` / PLE offload / MTP. Settings are backed up before an
  upgrade (`omlx_backup`) and restored on rollback (`omlx_restore`).

## 3. Outside findings tied to files (oMLX 0.8.5 release notes, fetched 2026-12-06)

| 0.8.5 change | Portal file/function it would touch | Verdict |
| --- | --- | --- |
| Qwen4 support: Lightning MTP, image input, INT8 activation prefill; **trust-remote-code required** | `config/backends.yaml` Qwen4 entries already declare `trust_remote_code: true`, `qwen4_ple_ssd_offload: true`, `mtp_enabled: true` (930-941, 1079-1090) | Changes nothing — the seat already runs the settings this release expects |
| Qwen3.8/3.6 fused sampler, MTP/DFlash decode up to +20% (vendor: Qwen3.8-27B oQ4e+MTP 144.1 → 163.2 tok/s on M5 Ultra) | no code; measurement target `scripts/speed_bench.py --engine pipeline --workspace auto-coding` and `--engine omlx --model Qwen3.8-27B-oQ4e-mtp` | Hypothesis to measure live — a vendor number is never the verdict |
| Parser-rejected tool calls now return an error instead of a plain stop (Inkling 2, MiniMax M3) | streamed non-Qwen seats (`Inkling-2-Mini-oQ4e-mtp` in omlx-general/omlx-security) | Watch item only; not the two seats in this trial |
| Qwen3 answers quoting </think>-tags stay in `content` (#5854) | `validation.py::_omlx_history` — `omlx_reasoning_history: inline_think` applies only to `flint` (`config/model_card_expectations.yaml` 357) | Changes nothing for Qwen4/Qwen3.8 |
| `/v1/completions` echo/logprobs → 400 | Pipeline only builds `/v1/chat/completions` for oMLX | Changes nothing in production |
| Embeddings Dense layers moved to MLX, vectors change | `router/embeddings.py` forwards `/v1/embeddings` to the platform embedder (:8946), not oMLX | Changes nothing |
| transformers 5.25 / "run make install" | source-install note; the venv wheel path carries its own deps | Changes nothing |

## 4. Orchestrator protocol (the measured before/after this item still owes)

House rules first: run on a quiet host — no WFE/UAT/hunt in flight (`engine_autoupdate.busy()`
names the same guard), stack up, and never from a worktree. Record every raw JSON output
under `docs/research/` or `reports/` with the engine version in the filename.

**A. Re-read on the live 0.8.5 (today's state)**

```bash
# Speed, through the production path (seat + route + timings):
uv run python scripts/speed_bench.py --engine pipeline --workspace auto-coding
uv run python scripts/speed_bench.py --engine pipeline --workspace security-investigator
# Direct-engine rows for the same checkpoints:
uv run python scripts/speed_bench.py --engine omlx --model Qwen3.8-27B-oQ4e-mtp
uv run python scripts/speed_bench.py --engine omlx --model Qwen4-35B-A3B-oQ4e-mtp
# Tool calls, through production's own injection on the seated checkpoints:
uv run python scripts/engine_contract_check.py omlx   # contract roster + tool_choice:required
```

What "worked" looks like: the pipeline rows name the intended backend/model
(`omlx-reasoning`/`omlx-coding`, `Qwen4-35B-A3B-oQ4e-mtp` / `Qwen3.8-27B-oQ4e-mtp`),
prefill/decode numbers present, and a tool turn on both seats returns structured
`tool_calls` (not prose). What "did not" looks like: a seat row classified
`refusal`/`no_answer`, raw tool markup in `content`, or a 0.8.4-era parse that now leaks.

**B. Strict same-host A/B (0.8.4 baseline)** — only if the repo-recorded "before" numbers
are judged insufficient. The updater's `venv.previous` was pruned after the successful
update, so 0.8.4 must be reinstalled from the wheel (existing machinery, no code):

```bash
cp ~/.omlx/settings.json ~/.omlx/settings.json.ab && cp ~/.omlx/model_settings.json ~/.omlx/model_settings.json.ab
uv run python scripts/omlx_venv_install.py --version 0.8.4        # stages + activates the 0.8.4 wheel
launchctl kickstart -k gui/$(id -u)/com.portal5.omlx && sleep 20
bash scripts/install_omlx_parsers.sh                              # deepseek_r1 parser: site-packages was replaced
# … run the §A benches again (this is the "before") …
uv run python scripts/omlx_venv_install.py --version 0.8.5        # back to 0.8.5
bash scripts/install_omlx_parsers.sh
uv run python - <<'PY'                                            # re-apply the forced tool_choice patch
from scripts.engine_autoupdate import omlx_apply_tool_choice_patch
print(omlx_apply_tool_choice_patch("0.8.5"))
PY
launchctl kickstart -k gui/$(id -u)/com.portal5.omlx && sleep 20
cp ~/.omlx/settings.json.ab ~/.omlx/settings.json && cp ~/.omlx/model_settings.json.ab ~/.omlx/model_settings.json
uv run python scripts/engine_contract_check.py omlx               # must pass; this is the 0.8.5 receipt
```

**C. The OOM leg** — one long real hunt on `security-investigator` at the seat's window;
watch `portal5_load_guard_headroom_bytes` / `portal5_load_guard_ceiling_bytes` during the
prefill and record `portal5_load_guard_refusals_total` before/after. A hunt that finishes
where 0.8.4 finished, with no new `prefill-safe-zone` refusal, is the pass.

## 5. Repo-recorded numbers for context (not re-measured here)

| Seat | When | Engine | Number | Source |
| --- | --- | --- | --- | --- |
| Qwen3.8-27B-oQ4e-mtp | 2026-08-14 intake | oMLX 0.6.0.dev1, MTP on | 17.5–18.6 tok/s vs 12.25 on the Ollama GGUF (~1.45×), 60–65% accept | backends.yaml 724-725; wiki unit-model-catalog-qwen3-8-27b-oQ4e-mtp |
| Qwen3.8-27B-oQ4e-mtp | 2026-11-27 A/B | oMLX 0.8.3-era | 31 tok/s at template-default xhigh (0/3 finish=stop); 38 tok/s at `reasoning_effort=medium` (3/3) | P5-OMLX-QWEN38-MTP-001, docs/findings/QWEN38_MTP_RUNAWAY_ROOT_20261127.md |
| Qwen3.8-27B-oQ4e-mtp | 0.8.5 release notes | oMLX 0.8.5, M5 Ultra (not this host) | 144.1 → 163.2 tok/s (+13%), temp 1.0 / top_p 0.95 / top_k 20 | jundot/omlx v0.8.5 notes |
| Qwen4-35B-A3B-oQ4e-mtp | — | — | no tok/s row recorded in the repo yet; first live rows should land here | — |

## 6. Result slots (fill from the §4 runs — leave empty until then)

- [ ] `auto-coding` pipeline row (workspace, route, served model, prefill/decode):
- [ ] `security-investigator` pipeline row:
- [ ] Qwen3.8 direct oMLX row:
- [ ] Qwen4 direct oMLX row:
- [ ] Tool-call verdict on both seats (structured / prose):
- [ ] Engine contract on 0.8.5 (rc, date):
- [ ] Load-guard gauges + refusal counters during one long hunt:
- [ ] (Protocol B only) 0.8.4 same-host rows:

## 7. Reported, not fixed (found on this walk)

- `scripts/engine_autoupdate.py` re-applies the `tool_choice` patch after an oMLX upgrade
  but never runs `scripts/install_omlx_parsers.sh`; the deepseek_r1 parser lives in
  `mlx_lm/tool_parsers/` and is silently lost whenever the upgrade moves `mlx_lm`
  (the 2026-09-25 class of loss). A staged venv upgrade copies the old venv, so it
  survives only while `mlx_lm`'s version is unchanged.
- `config/backends.yaml` (Inkling entry, ~line 902) cites `experiments/inkling_kv_ab.py`
  as evidence for the 2026-12-05 KV A/B; no such file exists in the repo.
- `~/.omlx/settings.json` floor (262144) and the watchdog are host-side; the venv remains
  `com.portal5.omlx` after the update, so no new data01 approval is pending
  (`venv.backup-085-pre-xgrammar` sits beside the serving venv as a manual backup).
