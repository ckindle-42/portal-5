# KV quantisation on a long seat: the trial is settled (2026-12-06)

Shortlist item 6 (`docs/research/LANDSCAPE_20261205.md`): "Turn on KV quantisation for one
long seat and re-read a real 128k document. oMLX affine8 where the build supports it, or
llama.cpp/Ollama FP8 KV on the Qwen3.6-35B-A3B GGUF fallback. Informs `compliance-reading` /
`general-deep` residency on 64 GB. Failure: the needle or the citation at the end of the
document moves."

This note records a run that already happened. The live A/B was executed and committed on
2026-12-05 22:26 as commit `8ea8a83ef` ("Inkling 2 Mini keeps its KV cache in 8 bits
(affine8), seat settings in the repo"), which is an ancestor of this branch's base
`d45673169`. The numbers below are that commit's receipt, not a new run of this lane.

## What was turned on, and where it lands

Seat: `Inkling-2-Mini-oQ4e-mtp` (`omlx-general`, `max_context_window: 262144`), oMLX 0.8.5.
`config/backends.yaml` declares the repo-side source of truth on that model entry:

```yaml
omlx_settings:
  turboquant_kv_enabled: true
  turboquant_kv_scheme: affine8
  turboquant_kv_bits: 8.0
```

`scripts/omlx_seat_defaults.py` (run by `./launch.sh sync-config`) applies the declared
keys to `~/.omlx/model_settings.json` and restarts oMLX when the file changed. affine8
converts the 7 full-attention cache layers (Inkling is hybrid; the linear layers carry no
KV).

Host state verified 2026-12-06 from this worktree (read-only): the host
`~/.omlx/model_settings.json` entry for the seat carries `turboquant_kv_enabled: true`,
`turboquant_kv_scheme: "affine8"`, `turboquant_kv_bits: 8.0`, and
`uv run python scripts/omlx_seat_defaults.py --dry-run` reports "oMLX per-model seat
defaults already current" — repo and host agree, nothing pending to apply.

## The measured before/after (live, 2026-12-05)

Document: `KNOWN_LIMITATIONS.md` + `CHANGELOG.md` + `config/MODEL_CATALOG.md` —
605,494 bytes as measured in this tree (184,332 + 69,011 + 352,151), consistent with the
committed 183K-token figure. Same document, same read, one variable:

| Arm | Peak memory | Wall time | Long-range answers |
| --- | --- | --- | --- |
| KV off (bf16) | 28.7 GB | 743 s | baseline |
| affine8 KV | 26.6 GB | 721 s | all three identical and correct |

−2.1 GB peak and −22 s on the same 183K-token read, with every long-range answer
unchanged — the item's failure condition ("the needle or the citation at the end of the
document moves") did not fire. The vendor's −28% figure (oMLX 0.8.5 release note, four
concurrent ~245K sessions) is not the verdict here; this table is.

## The GGUF arm: nothing to turn on

The reading seat `auto-compliance::reading` sits on
`hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k` (`context_limit: 131072`);
`general-deep` (`auto-daily::deep`) sits on the Qwen3.8 96k GGUF tag. Both are Ollama, and
`OLLAMA_KV_CACHE_TYPE=q8_0` with `OLLAMA_FLASH_ATTENTION=1` is already the standing
daemon-global default (`.env.example`, `deploy/portal-5/docker-compose.yml`, host
LaunchDaemon per `docs/TASK_MEMORY_FOOTPRINT_REDUCTION_V1.md`). Ollama's documented KV
types are `f16`/`q8_0`/`q4_0` and quantised KV requires flash attention
(`docs/engine_research/gguf_20261114.md`); llama.cpp 1.0.0's FP8 KV (`-ctk/-ctv f8_e4m3`)
is not in that set, so on this stack q8_0 *is* the 8-bit KV on the GGUF side, and it has
been on since before this item was written. The item's GGUF alternative resolves to "keep
the standing default", not a change.

Pipeline effect: none needed. The load guard already sizes Ollama KV at the q8_0 rate
(`portal/platform/inference/load_guard.py` `_cache_bytes`, default `q8_0`) and takes oMLX
residency from the engine's own reporting, so affine8's saving shows up through the engine,
not through a Pipeline estimate.

## What was not preserved, and the still-open seat

- The instrument cited at the seat's config comment, `experiments/inkling_kv_ab.py`, was
  never committed — the receipt's numbers are preserved (commit message + config comment),
  the harness is not. The three long-range questions' text and the peak-memory measurement
  method are likewise not in the tree. A fresh receipt below should state its own method.
- The hunt seat `Qwen4-35B-A3B-oQ4e-mtp` (`omlx-reasoning`, 262144 declared) has
  `omlx_settings` but no turboquant keys: affine8 evidence exists only for Inkling's hybrid
  attention, and a Qwen4 turn is a separate trial. Not touched here — one long seat was the
  ask.

## Fresh-receipt recipe (orchestrator, live checkout)

1. Confirm the running oMLX is serving the seat with affine8 active (file state is
   verified above; this checks the process):
   `curl -s localhost:8085/health | python3 -m json.tool | grep -A6 engine_pool`
   and compare the oMLX process start time against `~/.omlx/model_settings.json` mtime —
   the process must postdate the last settings write. If it does not:
   `./launch.sh sync-config` (re-applies and restarts only on drift).
2. Re-read the same document: concatenate the three files above, send one prompt carrying
   the document through the pipeline seat (`omlx-general` / `Inkling-2-Mini-oQ4e-mtp`),
   with three checkable questions whose answers sit near the end of each file, and record
   peak memory with a named method (e.g. oMLX `/health` `engine_pool` residency during the
   read). A receipt that passes: same answers with citations intact, peak below the 28.7 GB
   bf16 baseline and near the 26.6 GB affine8 figure. A receipt that fails: a moved needle
   or citation — then affine8 comes off the seat and the failure is recorded here.
