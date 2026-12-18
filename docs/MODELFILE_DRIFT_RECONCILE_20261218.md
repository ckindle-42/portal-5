# Modelfile drift reconciliation — 2026-12-18

Report only. No model, Modelfile, tag, or config was created, changed, deleted, or reseated.
Read on the live Ollama at `http://localhost:11434` by calling `modelfile_drift_results`
(`scripts/engine_contract_check.py`). That path is `GET /api/tags` plus `POST /api/show`.
It does not load a model and does not send a chat turn. The full `engine_contract_check.py ollama`
arm was not run: it sends probe turns and writes `~/.portal5/engine_contract.json`.

Disk recipes: 75 `config/modelfiles/*.Modelfile` files. The index skips the two
`*.preloss.Modelfile` records (`scripts/engine_contract_check.py` `_recipe_index`), so 73 recipes are indexed.
The earlier "76 files" count is not what this tree has.

## Coverage, quoted

```
info: modelfile drift coverage | 67 of 142 served tags vs committed recipes; 75 without a recipe (exempt by rule); 30 reseat-20261217 copies skipped; 0 show failures; 6 recipes without a served tag
```

Same shape the safeguard reported at merge `93e2b73cb`: 67 of 142 served tags paired to a
committed recipe, 75 counted as without a recipe, 30 `reseat-20261217` copies skipped, 0 show failures.
Served tags including backups: 172. Of the 67 pairs, `_verdict` returned match 33, intact 31, drift 3.
Two of the three drift rows are rewritten to `exempt` before they are printed. One is printed as `DRIFT`.

## Bucket counts

Every served tag is in exactly one bucket. The checker's "67" and "75" are its pairing counts;
four of the 75 have a recipe the name/sha tiers did not bind, and 22 of the 75 are the `FROM` parent
of a recipe. Those are reclassified below. The coverage arithmetic is unchanged.

| Bucket | Tags | Where they sit in the coverage line |
|---|---:|---|
| exact match to the committed recipe | 33 | inside the 67 |
| intentional configuration (intact: every recipe directive is on the live tag) | 31 | inside the 67 |
| documented exemption (Tongyi renderer, exemption fired) | 2 | inside the 67 |
| known-unrecoverable stand-in (AgentWorld sha) | 1 | inside the 67, printed as DRIFT |
| intentional configuration (library parent named by a recipe `FROM`) | 22 | inside the 75 |
| intentional configuration (recipe exists; matcher did not bind it; forced verdict intact) | 4 | inside the 75, and inside the "6 recipes without a served tag" |
| documented exemption (ledger: no Modelfile) | 2 | inside the 75 |
| missing reference recipe (tag string is in `config/backends.yaml` or `config/portal.yaml`; no recipe; not a `FROM` parent) | 42 | inside the 75 |
| unmanaged artifact (tag string is in neither of those files) | 5 | inside the 75 |
| backup/reseat tag | 30 | the 30 skipped copies |
| **served total** | **172** | 142 compared + 30 skipped |

Confirmed unintended drift: **none.**

## Confirmed unintended drift

Empty. The only non-exempt `DRIFT` row is the AgentWorld weight-sha stand-in, classified below.
No paired tag is missing a sampling, renderer, stop, or `num_ctx` line that the recovery ledger
treated as an accidental live edit still present today. Gaston both match their recipes, including
`RENDERER lfm2` / `PARSER lfm2-thinking`. Nothing was force-fixed.

## Paired tags

`_verdict` (`scripts/engine_contract_check.py`) is exact-set match first. If that fails, drift means
a recipe directive or recipe weight sha is absent from the live show, after dropping TEMPLATE.
Intact means every recipe directive is present and the live show has extra lines. Extra lines are
not drift. `FROM` lines are dropped before the directive compare; weight shas are compared separately,
so a recipe that says `FROM <parent-tag>` and a show that prints the resolved blob stay intact when
the only sha difference is that resolved blob.

### Exact match (33)

Official detail on each row: `matches committed recipe (recipe <file> via <how>)`.

| Tag | Recipe |
|---|---|
| `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx24k` | `fredrezones55-Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-Q4-ctx24k.Modelfile` |
| `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx8k` | `fredrezones55-Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-Q4-ctx8k.Modelfile` |
| `hf.co/deepreinforce-ai/Ornith-1.0-35B-GGUF:Q4_K_M-ctx64k` | `hf.co-deepreinforce-ai-Ornith-1.0-35B-GGUF-Q4_K_M-ctx64k.Modelfile` |
| `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf` | `hf.co-douyamv-Gemma-4-31B-JANG_4M-CRACK-GGUF-gemma-4-31b-jang-crack-Q4_K_M.gguf.Modelfile` |
| `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf-ctx8k` | `hf.co-douyamv-Gemma-4-31B-JANG_4M-CRACK-GGUF-gemma-4-31b-jang-crack-Q4_K_M.gguf-ctx8k.Modelfile` |
| `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0-ctx8k` | `hf.co-fdtn-ai-Foundation-Sec-8B-Reasoning-Q8_0-GGUF-Q8_0-ctx8k.Modelfile` |
| `hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M` | `hf.co-gaston-parravicini-LFM2.5-8B-A1B-Uncensored-Gaston-GGUF-q4_K_M.Modelfile` |
| `hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M-ctx8k` | `hf.co-gaston-parravicini-LFM2.5-8B-A1B-Uncensored-Gaston-GGUF-q4_K_M-ctx8k.Modelfile` |
| `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:Q4_K_M` | `hf.co-mradermacher-Huihui-Qwen3.6-35B-A3B-abliterated-GGUF-Q4_K_M.Modelfile` |
| `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx32k` | `hf.co-mradermacher-Huihui-Qwen3.6-35B-A3B-abliterated-GGUF-q4_K_M-ctx32k.Modelfile` |
| `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx8k` | `hf.co-mradermacher-Huihui-Qwen3.6-35B-A3B-abliterated-GGUF-q4_K_M-ctx8k.Modelfile` |
| `hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M` | `hf.co-mradermacher-gemma-4-E4B-it-OBLITERATED-GGUF-Q4_K_M.Modelfile` |
| `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M` | `hf.co-sjakek-Nex-N2-mini-GGUF-UD-Q4_K_M.Modelfile` |
| `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx16k` | `hf.co-sjakek-Nex-N2-mini-GGUF-UD-Q4_K_M-ctx16k.Modelfile` |
| `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx32k` | `hf.co-sjakek-Nex-N2-mini-GGUF-UD-Q4_K_M-ctx32k.Modelfile` |
| `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx32k` | `hf.co-unsloth-Qwen3.6-35B-A3B-GGUF-UD-Q4_K_XL-ctx32k.Modelfile` |
| `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx96k` | `hf.co-unsloth-Qwen3.6-35B-A3B-GGUF-UD-Q4_K_XL-ctx96k.Modelfile` |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M` | `hf.co-unsloth-Qwen3.8-27B-GGUF-Q4_K_M.Modelfile` |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx128k` | `hf.co-unsloth-Qwen3.8-27B-GGUF-Q4_K_M-ctx128k.Modelfile` |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx32k` | `hf.co-unsloth-Qwen3.8-27B-GGUF-Q4_K_M-ctx32k.Modelfile` |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` | `hf.co-unsloth-Qwen3.8-27B-GGUF-Q4_K_M-ctx96k.Modelfile` |
| `huihui_ai/Qwen3.6-abliterated:27b` | `huihui_ai-Qwen3.6-abliterated-27b.Modelfile` |
| `huihui_ai/Qwen3.6-abliterated:27b-ctx32k` | `huihui_ai-Qwen3.6-abliterated-27b-ctx32k.Modelfile` |
| `huihui_ai/qwen3.5-abliterated:9b` | `huihui_ai-qwen3.5-abliterated-9b.Modelfile` |
| `huihui_ai/qwen3.5-abliterated:9b-ctx64k` | `huihui_ai-qwen3.5-abliterated-9b-ctx64k.Modelfile` |
| `huihui_ai/qwen3.5-abliterated:9b-ctx8k` | `huihui_ai-qwen3.5-abliterated-9b-ctx8k.Modelfile` |
| `omnicoder2:9b-q4_k_m` | `omnicoder2-9b-q4_k_m.Modelfile` |
| `omnicoder2:9b-q4_k_m-ctx8k` | `omnicoder2-9b-q4_k_m-ctx8k.Modelfile` |
| `orcacyber-nano-1.0:ctx64k` | `orcacyber-nano-1.0-ctx64k.Modelfile` |
| `portal5/hauhaucs-qwen36-35b:q4_K_M-ctx256k` | `portal5-hauhaucs-qwen36-35b-q4_K_M-ctx256k.Modelfile` |
| `portal5/omnicoder2-9b:q4_K_M-ctx256k` | `portal5-omnicoder2-9b-q4_K_M-ctx256k.Modelfile` |
| `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k` | `portal5-orcarouter-inkling-2-mini-abliterated-mix16g-ctx32k.Modelfile` |
| `portal5/ornith15ab-35b:q4_K_M-ctx256k` | `portal5-ornith15ab-35b-q4_K_M-ctx256k.Modelfile` |

Gaston is in this table on purpose. Both live tags equal
`hf.co-gaston-parravicini-LFM2.5-8B-A1B-Uncensored-Gaston-GGUF-q4_K_M.Modelfile` and the `-ctx8k` file,
which include `RENDERER lfm2` and `PARSER lfm2-thinking`. The 2026-12-17 ledger's "missing RENDERER"
diff is not what `/api/show` returns now. Reseat copies of both tags still exist and were not opened
by the sweep (suffix skip). Do not re-apply or strip the renderer.

Foundation-Sec `:Q8_0-ctx8k` is also an exact match, so the `_DRIFT_EXEMPT` entry did not fire.
Match requires the recipe sha set to equal the live sha set. The recipe `FROM` is blob `eaa07ba4…`,
the pre-loss pin in `docs/MODEL_TUNING_LEDGER_20261217.md`. The live ctx8k tag therefore carries that pin.

### Intentional configuration — intact (31)

Every committed directive is on the live tag. The extras are Ollama's show expansion of a short recipe
(`FROM <parent>` plus the one parameter the file records): library TEMPLATE, the parent's renderer/parser
and default sampling, and the resolved blob sha. Two extras are operational and still not drift:
`gemma4:12b-it-q4_K_M-ctx16k` has a `DRAFT` blob, and `qwen4:35b-a3b-q4_K_M-ctx128k` has
`PARAMETER draft_num_predict 4`.

| Tag | Recipe | Live-only, beyond the recipe |
|---|---|---|
| `bespoke-minicheck:latest` | `bespoke-minicheck-latest.Modelfile` | library SYSTEM + stop <|eot_id|> + temperature 0 (recipe file is only FROM) |
| `gemma4:12b-it-q4_K_M-ctx16k` | `gemma4-12b-it.Q4_K_M-ctx16k.Modelfile` | DRAFT blob + gemma4 renderer/parser + default sampling (show bake) |
| `gemma4:12b-it-qat-ctx16k` | `gemma4-12b-it-qat-ctx16k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `gemma4:26b-a4b-it-q4_K_M-t0p0-ctx128k` | `gemma4-26b-a4b-it-q4_K_M-t0p0-ctx128k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `gemma4:26b-a4b-it-q4_K_M-t0p3-ctx128k` | `gemma4-26b-a4b-it-q4_K_M-t0p3-ctx128k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `gemma4:26b-a4b-it-qat-ctx128k` | `gemma4-26b-a4b-it-qat-ctx128k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `gemma4:26b-a4b-it-qat-ctx16k` | `gemma4-26b-a4b-it-qat-ctx16k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `gemma4:26b-a4b-it-qat-ctx32k` | `gemma4-26b-a4b-it-qat-ctx32k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `gemma4:26b-a4b-it-qat-ctx64k` | `gemma4-26b-a4b-it-qat-ctx64k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `gemma4:26b-a4b-it-qat-ctx8k-hunt` | `gemma4-26b-a4b-it-qat-ctx8k-hunt.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `gemma4:31b-it-qat-ctx16k` | `gemma4-31b-it-qat-ctx16k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `gemma4:e4b-it-qat-ctx16k` | `gemma4-e4b-it-qat-ctx16k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `glm-4.7-flash:Q4_K_M-ctx24k` | `glm-4.7-flash.Q4_K_M-ctx24k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `glm-4.7-flash:Q4_K_M-ctx24k-agentic` | `glm-4.7-flash.Q4_K_M-ctx24k-agentic.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `glm-4.7-flash:Q4_K_M-ctx32k-agentic` | `glm-4.7-flash.Q4_K_M-ctx32k-agentic.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `glm-4.7-flash:Q4_K_M-ctx64k-agentic` | `glm-4.7-flash.Q4_K_M-ctx64k-agentic.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `granite4.1:30b-ctx96k` | `granite4.1-30b-ctx96k.Modelfile` | resolved weight sha and/or TEMPLATE only (no extra directive) |
| `hf.co/bartowski/K2-Horizon-MoVA-36B-A4B-GGUF:Q4_K_M-ctx64k` | `hf.co-bartowski-K2-Horizon-MoVA-36B-A4B-GGUF-Q4_K_M-ctx64k.Modelfile` | resolved weight sha and/or TEMPLATE only (no extra directive) |
| `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k` | `hf.co-bartowski-NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF-Q4_K_M-ctx32k.Modelfile` | resolved weight sha and/or TEMPLATE only (no extra directive) |
| `hf.co/bartowski/THUDM_GLM-Z1-32B-0414-GGUF:Q4_K_M-ctx32k` | `hf.co-bartowski-THUDM_GLM-Z1-32B-0414-GGUF-Q4_K_M-ctx32k.Modelfile` | resolved weight sha and/or TEMPLATE only (no extra directive) |
| `hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx32k` | `hf.co-mradermacher-VulnLLM-R-7B-GGUF-q4_K_M-ctx32k.Modelfile` | resolved weight sha and/or TEMPLATE only (no extra directive) |
| `hf.co/openbmb/MiniCPM5-1B-GGUF:Q4_K_M` | `hf.co-openbmb-MiniCPM5-1B-GGUF-Q4_K_M.Modelfile` | four PARAMETER stop lines + resolved weight sha |
| `hf.co/ressl/Ornith-1.5-35B-A3B-uncensored-GGUF:Q4_K_M` | `hf.co-ressl-Ornith-1.5-35B-A3B-uncensored-GGUF-Q4_K_M.Modelfile` | resolved weight sha and/or TEMPLATE only (no extra directive) |
| `hf.co/unsloth/LFM2.5-24B-A2B-GGUF:UD-Q4_K_XL-ctx96k` | `hf.co-unsloth-LFM2.5-24B-A2B-GGUF-UD-Q4_K_XL-ctx96k.Modelfile` | resolved weight sha and/or TEMPLATE only (no extra directive) |
| `hf.co/unsloth/flint-GGUF:UD-Q4_K_XL-ctx256k` | `hf.co-unsloth-flint-GGUF-UD-Q4_K_XL-ctx256k.Modelfile` | resolved weight sha and/or TEMPLATE only (no extra directive) |
| `lfm2.5:8b-ctx16k` | `lfm2.5-8b-ctx16k.Modelfile` | RENDERER lfm2 + PARSER lfm2-thinking (recipe records sampling/num_ctx only) |
| `mistral-small3.2:24b-ctx16k` | `mistral-small3.2-24b-ctx16k.Modelfile` | library SYSTEM card + temperature 0.15 (show bake) |
| `portal5/spark-x2.6:q4_K_M-ctx64k` | `portal5-spark-x2.6-q4_K_M-ctx64k.Modelfile` | resolved weight sha and/or TEMPLATE only (no extra directive) |
| `qwen3-vl:32b-ctx16k` | `qwen3-vl-32b-ctx16k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `qwen3.5:9b-q4_K_M-ctx16k` | `qwen3.5-9b.Q4_K_M-ctx16k.Modelfile` | show-baked renderer/parser/sampling and resolved weight sha; every recipe directive is present |
| `qwen4:35b-a3b-q4_K_M-ctx128k` | `qwen4-35b-a3b-q4_k_m-ctx128k.Modelfile` | PARAMETER draft_num_predict 4 + resolved weight shas |

`bespoke-minicheck-latest.Modelfile` is the single line `FROM bespoke-minicheck:latest`. The live show
carries the library SYSTEM, `stop <|eot_id|>`, and `temperature 0`, which the tuning ledger records as
the pre-loss target (`docs/MODEL_TUNING_LEDGER_20261217.md`, bespoke row: live matches target). The
committed file under-records that target. The live tag does not drift from it.

`hf.co/unsloth/LFM2.5-24B-A2B-GGUF:UD-Q4_K_XL-ctx96k` is intact against a recipe that is only
`FROM` the base tag plus `PARAMETER num_ctx 98304`. It does not carry `RENDERER lfm2`. That is the
always-think setup: `config/ollama_modelfiles/renderers.yaml` `allow` keeps the raw template because
`lfm2` / `lfm2-thinking` failed the conformance probe (`config/ollama_modelfiles/README.md`,
live verification 2026-10-29: think=false still leaks). Do not force that pair onto this tag.
`lfm2.5:8b-ctx16k` is the other shape: the recipe records sampling only, and the live show adds
`RENDERER lfm2` / `PARSER lfm2-thinking`, which `renderers.yaml` already documents on the 8B tags.
Intact, not a missing-recipe drift.

### Documented exemption — Tongyi (2)

Official rows:

```
info: modelfile huihui_ai/tongyi-deepresearch-abliterated:latest | exempt — DRIFT (report-only): missing RENDERER qwen3-coder | PARSER qwen3-coder; recipe adds RENDERER/PARSER qwen3-coder the live tag cannot keep (conformance probe)
info: modelfile huihui_ai/tongyi-deepresearch-abliterated:latest-ctx64k | exempt — DRIFT (report-only): missing RENDERER qwen3-coder | PARSER qwen3-coder; recipe adds RENDERER/PARSER qwen3-coder the live tag cannot keep (conformance probe)
```

Full directive diff, same shows: missing `RENDERER qwen3-coder` and `PARSER qwen3-coder` on both tags.
Live-only lines are `PARAMETER repeat_penalty 1` and the `<|im_start|>` / `<|im_end|>` stops.
Weight sha on the show is `d8dedb5ffdb6ec5a…`, the registry digest in `docs/MODEL_RECOVERY_20261217.md`.
The recipe `FROM` is the tag name, so that sha is live-only relative to the file, not a weight change.
Exemption source: `_DRIFT_EXEMPT` in `scripts/engine_contract_check.py` (the conformance-probe reason).
The tuning ledger records the same gap (Tongyi ×2: target adds the qwen3-coder pair, live lacks it).
No reseat copy of either Tongyi tag is in the 30. Do not retry the renderer.

### Known-unrecoverable stand-in — AgentWorld (1)

Official row:

```
info: modelfile portal5/agentworld-35b:ud-q4_K_XL-ctx256k | DRIFT (report-only): from-sha missing 8ba0b6bf26d2 (recipe portal5-agentworld-35b-ud-q4_K_XL-ctx256k.Modelfile via derived name)
```

Directive diff is empty (`missing=[]`, `extras=[]`). The only gap is the weight sha:
recipe `FROM` `8ba0b6bf26d214f1…` is absent from the show; the show's blob is `106ebe66149eb474…`.
`docs/MODEL_RECOVERY_20261217.md` (AgentWorld section): `8ba0b6bf` is not on local blobs, hf-cache, or
thebrain; the seated file is the published Unsloth UD-Q4_K_XL `106ebe66149e…`. Class there is
RECOVERABLE-SAME-FAMILY for the seated file, and the original sha was still unread on the NAS.
`docs/MODEL_TUNING_LEDGER_20261217.md` lists it under "No (missing source artifact)": metadata-identical,
not byte-identical. The installed `hf.co/unsloth/Qwen-AgentWorld-35B-A3B-GGUF:UD-Q4_K_XL` tag is that
same `106ebe66…` blob and has no recipe of its own (unmanaged artifact, below).

Recommended action, not taken: leave the seated tag. Do not `ollama create` from the committed recipe;
the `8ba0b6bf` blob is the one the recovery could not find. Optional later: teach the safeguard an
exemption so this row stops printing as `DRIFT`. That would be a code change, not a model change.

## The 75 the checker counts as without a recipe

A tag lands here when neither the derived-name tiers nor a unique `FROM` weight sha binds a recipe
(`modelfile_drift_results`). "Exempt by rule" in the coverage line means that, not `_DRIFT_EXEMPT`.

### Library parents (22) — intentional configuration

The tag is the `FROM` target of at least one indexed recipe. The derived tag carries the committed
parameter; the parent is the installed base. No separate recipe is supposed to bind.

- `gemma4:12b-it-q4_K_M`
- `gemma4:12b-it-qat`
- `gemma4:26b-a4b-it-q4_K_M-ctx128k`
- `gemma4:26b-a4b-it-qat`
- `gemma4:26b-a4b-it-qat-ctx8k`
- `gemma4:31b-it-qat`
- `gemma4:e4b-it-qat`
- `glm-4.7-flash:Q4_K_M`
- `glm-4.7-flash:Q4_K_M-ctx64k`
- `granite4.1:30b`
- `hf.co/bartowski/K2-Horizon-MoVA-36B-A4B-GGUF:Q4_K_M`
- `hf.co/bartowski/Kwaipilot_KAT-Coder-V2.5-Dev-GGUF:Q4_K_M` — published substitute for the lost `kat-coder-v2.5-dev` import. See preloss below.
- `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M`
- `hf.co/bartowski/THUDM_GLM-Z1-32B-0414-GGUF:Q4_K_M`
- `hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M`
- `hf.co/unsloth/LFM2.5-24B-A2B-GGUF:UD-Q4_K_XL` — always-think allow (`renderers.yaml` `allow`; probe refused `lfm2`/`lfm2-thinking`). Do not force-fix.
- `hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q4_K_M`
- `lfm2.5:8b`
- `mistral-small3.2:24b`
- `qwen3-vl:32b`
- `qwen3.5:9b-q4_K_M`
- `qwen4:35b-a3b-q4_K_M`

### Matcher miss (4) — recipe exists, forced verdict intact

The filename is not `tag.replace('/', '-').replace(':', '-')`, and the recipe `FROM` is a tag name
with no blob sha, so `_match_by_sha` cannot see it (`_from_shas` only reads shas on `FROM` lines).
Each live tag was shown again and passed through `_verdict` against that file. All four are intact:
every recipe directive is present. The coverage line still counts the tag as having no recipe and
counts the file as a recipe without a served tag.

| Live tag | Recipe the tiers did not bind | Forced verdict |
|---|---|---|
| `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k` | `qwen3.6-35b-a3b-ud-q4_k_xl-ctx128k.Modelfile` | intact; live-only `RENDERER`/`PARSER qwen3.5`. Recipe is `FROM` the ctx96k tag, stops, `num_ctx 131072`. |
| `hf.co/bartowski/Kwaipilot_KAT-Coder-V2.5-Dev-GGUF:Q4_K_M-ctx32k` | `kat-coder-v2.5-dev-q4_k_m-ctx32k.Modelfile` | intact; live-only `RENDERER`/`PARSER qwen3.5`. Recipe is `FROM` the bartowski base, `num_ctx 32768`. Show blob `4221c26e…`. |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q4_K_M-ctx32k` | `qwen38-27b-ud-q4_k_m-ctx32k.Modelfile` | intact; live-only qwen3.5 renderer/parser and stop lines. Recipe is `FROM` the UD base, `num_ctx 32768`. |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q4_K_M-ctx96k` | `qwen38-27b-ud-q4_k_m-ctx96k.Modelfile` | intact; same extras. Recipe `num_ctx 98304`. |

Recommended action, not taken: point the name tier at these files (derived filename, or a sha on `FROM`).
Do not recreate the tags. They already contain the recipe lines.

### Documented exemption — no Modelfile (2)

`inkling-2-mini:ctx256k` and `inkling-2-mini:latest`. The tuning ledger's stable-file table marks
`inkling-2-mini:ctx256k` as "none (skip row; no Modelfile)" and the per-tag row says the installed
safetensors pack must not be replaced by a registry GGUF pull. `:latest` is the same family with no
committed file either. Both shows are `FROM` the tag name itself.

### Missing reference recipe (42)

The tag string occurs in `config/backends.yaml` or `config/portal.yaml`. No indexed recipe binds it,
and it is not a recipe `FROM` parent. The safeguard is right that there is no committed recipe.
That is a missing reference, not a live Modelfile that diverged from one. No restore follows from it.

`hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0` is in this list and is the important one:
its show `FROM` is blob `cd21e8dbb0f3b661…`, the HF file the recovery doc and the tuning ledger
distinguish from the pre-loss pin `eaa07ba4…`. The ctx8k tag now matches `eaa07ba4`. The exemption
text on the ctx8k tag ("live pull history documented open") describes this base tag, which the
sweep does not compare to any recipe.

- `deepseek-r1:32b-q4_k_m` — FROM /Volumes/data01/ollama/models/blobs/sha256-bed9b0f551f5b95bf9da5888a48f0f87c37ad6b72519c4cbd775f54ac0b9fc62
- `devstral-small-2:latest` — FROM /Volumes/data01/ollama/models/blobs/sha256-c580819bed79c92d01a42227bd6d8fd66b9ec60d5329f5eb73f812f156af7807
- `devstral-small-2:latest-ctx8k` — FROM /Volumes/data01/ollama/models/blobs/sha256-c580819bed79c92d01a42227bd6d8fd66b9ec60d5329f5eb73f812f156af7807
- `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4` — FROM /Volumes/data01/ollama/models/blobs/sha256-2f5a5f480849032256ba35170f4e24d869bdd5eb7c989f6370b25883b57b3eb9
- `gemma4:12b-it-qat-ctx8k` — FROM /Volumes/data01/ollama/models/blobs/sha256-faff1a63667fac17ac5e777f47114688fcefea96e220e211aaa8d62c2c4561f1
- `gemma4:26b-a4b-it-q4_K_M` — FROM /Volumes/data01/ollama/models/blobs/sha256-7121486771cbfe218851513210c40b35dbdee93ab1ef43fe36283c883980f0df
- `gemma4:26b-a4b-it-q4_K_M-ctx64k` — FROM /Volumes/data01/ollama/models/blobs/sha256-7121486771cbfe218851513210c40b35dbdee93ab1ef43fe36283c883980f0df
- `gemma4:31b-it-qat-ctx8k` — FROM /Volumes/data01/ollama/models/blobs/sha256-0374ce7b0124db9ba96fc649e835c531223ee224a497ce88a374baaea10932ec
- `gemma4:e4b-it-qat-ctx8k` — FROM /Volumes/data01/ollama/models/blobs/sha256-e8b6a059ba86947a44ace84d6e5679795bc41862c25c30513142588f0e9dba1d
- `granite4.1:30b-ctx16k` — FROM /Volumes/data01/ollama/models/blobs/sha256-b33e4376e3581d11236ea53ced6b38399f6e91c0a391488486dc0827972f23f6
- `granite4.1:30b-ctx64k` — FROM /Volumes/data01/ollama/models/blobs/sha256-b33e4376e3581d11236ea53ced6b38399f6e91c0a391488486dc0827972f23f6
- `granite4.1:8b` — FROM /Volumes/data01/ollama/models/blobs/sha256-ed902ac9eb6adce5a90c6a08c8ea201b50e23fdc5976d1cd0362006afac5309e
- `granite4.1:8b-ctx16k` — FROM /Volumes/data01/ollama/models/blobs/sha256-ed902ac9eb6adce5a90c6a08c8ea201b50e23fdc5976d1cd0362006afac5309e
- `granite4.1:8b-ctx8k` — FROM /Volumes/data01/ollama/models/blobs/sha256-ed902ac9eb6adce5a90c6a08c8ea201b50e23fdc5976d1cd0362006afac5309e
- `hermes3:8b` — FROM /Volumes/data01/ollama/models/blobs/sha256-c8985d236593f7a17da2a3da49588aa951a9b1e57ce97753364fbf59e63af84a
- `hf.co/coder543/North-Mini-Code-1.0-QAD-GGUF:NVFP4` — FROM /Volumes/data01/ollama/models/blobs/sha256-e9d6e9816052ecbd21af67020eb51f568784121e47212b077c06b4a599b7ae6e
- `hf.co/coder543/North-Mini-Code-1.0-QAD-GGUF:NVFP4-ctx8k` — FROM /Volumes/data01/ollama/models/blobs/sha256-e9d6e9816052ecbd21af67020eb51f568784121e47212b077c06b4a599b7ae6e
- `hf.co/deepreinforce-ai/Ornith-1.0-35B-GGUF:Q4_K_M` — FROM /Volumes/data01/ollama/models/blobs/sha256-ff25291b2599fb927a835e624d2b3540106af61761c3fa57ac4264046dbec002
- `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0` — FROM /Volumes/data01/ollama/models/blobs/sha256-cd21e8dbb0f3b66156c864e2c33b4edc390070a142e6fab82bc0f61fa157c5f4
- `hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx8k` — FROM /Volumes/data01/ollama/models/blobs/sha256-22ef4df3a60aa194d85b88808d54b258631aa920d9926a89a3fb353190143817
- `hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M-ctx2k` — FROM /Volumes/data01/ollama/models/blobs/sha256-261dd5feb414b973867491cc98e29f0b104d1a22f36299d8aea43421f835fa54
- `hf.co/unsloth/DeepSeek-R1-0528-Qwen3-8B-GGUF:Q4_K_XL` — FROM /Volumes/data01/ollama/models/blobs/sha256-d52981546abfe5777437f9cd6e5562c850bc0b288e651297f711cec442737f5c
- `hf.co/unsloth/DeepSeek-R1-0528-Qwen3-8B-GGUF:Q4_K_XL-ctx64k` — FROM /Volumes/data01/ollama/models/blobs/sha256-d52981546abfe5777437f9cd6e5562c850bc0b288e651297f711cec442737f5c
- `hf.co/unsloth/Magistral-Small-2509-GGUF:Q8_0` — FROM /Volumes/data01/ollama/models/blobs/sha256-8638a8ce8e62a52e605037e86337089452ba0f54137896d1275cc73f38baf054
- `hf.co/unsloth/Magistral-Small-2509-GGUF:Q8_0-ctx64k` — FROM /Volumes/data01/ollama/models/blobs/sha256-8638a8ce8e62a52e605037e86337089452ba0f54137896d1275cc73f38baf054
- `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL` — FROM /Volumes/data01/ollama/models/blobs/sha256-707a55a8a4397ecde44de0c499d3e68c1ad1d240d1da65826b4949d1043f4450
- `hf.co/unsloth/flint-GGUF:UD-Q4_K_XL` — FROM /Volumes/data01/ollama/models/blobs/sha256-63c2ecc461ca545134b670c660e76fa20f47240f8d39b6510bfd21c4dd6e072f
- `huihui_ai/Qwen3.6-abliterated:27b-ctx8k` — FROM /Volumes/data01/ollama/models/blobs/sha256-9ea43be17d50a027501aa6adb51086291f1911eebca7e3761974440349b4c168
- `huihui_ai/gemma-4-abliterated:E2b-qat` — FROM /Volumes/data01/ollama/models/blobs/sha256-6bc1f421ba870b01a2efbb6904a28bda0ae3ccde57b18eb5e9203c3db05effe9
- `lfm2.5:8b-ctx8k` — FROM /Volumes/data01/ollama/models/blobs/sha256-63c9be0cc3d5d7b0377161064a74c82b1a5a6ee9ba4a9a3cf034293d6dd09282
- `mistral-small3.2:24b-instruct-2506-q4_K_M` — FROM /Volumes/data01/ollama/models/blobs/sha256-41a5b0c36a28a3a0480ce2e4007d3a21e3298be70e2b9a103960581412997dca
- `phi4-mini-reasoning:latest` — FROM /Volumes/data01/ollama/models/blobs/sha256-f4dd2368e6c32725dc1c5c5548ae9ee2724d6a79052952eb50b65e26288022c4
- `phi4-mini-reasoning:latest-ctx24k` — FROM /Volumes/data01/ollama/models/blobs/sha256-f4dd2368e6c32725dc1c5c5548ae9ee2724d6a79052952eb50b65e26288022c4
- `portal5/gemma4-26b-heretic:q4_K_M-ctx256k` — FROM /Volumes/data01/ollama/models/blobs/sha256-b8b76e7206ab7343821f02ed4ad6b4927abe7767a0e7a648354c2e0b98d32b1e
- `portal5/laguna-xs21:q4_K_M-ctx128k` — FROM /Volumes/data01/ollama/models/blobs/sha256-1ac7079101fca5a6df8c5a7523a3c30ea7d1c0e4b1258090e7d6d4039287f6cb
- `qwen3-coder:30b-a3b-q4_K_M` — FROM /Volumes/data01/ollama/models/blobs/sha256-1194192cf2a187eb02722edcc3f77b11d21f537048ce04b67ccf8ba78863006a
- `qwen3-coder:30b-a3b-q4_K_M-ctx16k` — FROM /Volumes/data01/ollama/models/blobs/sha256-1194192cf2a187eb02722edcc3f77b11d21f537048ce04b67ccf8ba78863006a
- `qwen3-coder:30b-a3b-q4_K_M-ctx32k` — FROM /Volumes/data01/ollama/models/blobs/sha256-1194192cf2a187eb02722edcc3f77b11d21f537048ce04b67ccf8ba78863006a
- `qwen3.6:27b-q4_K_M` — FROM /Volumes/data01/ollama/models/blobs/sha256-83c54730a5fea8a0958598c01617c1419c431e93b33bacf980b49a420c798926
- `qwen3.6:27b-q4_K_M-ctx16k` — FROM /Volumes/data01/ollama/models/blobs/sha256-83c54730a5fea8a0958598c01617c1419c431e93b33bacf980b49a420c798926
- `qwen3.6:27b-q4_K_M-ctx4k` — FROM /Volumes/data01/ollama/models/blobs/sha256-83c54730a5fea8a0958598c01617c1419c431e93b33bacf980b49a420c798926
- `supergemma4-26b-uncensored:Q4_K_M-ctx64k` — FROM /Volumes/data01/ollama/models/blobs/sha256-e773b0a209d48524f9d485bca0818247f75d7ddde7cce951367a7e441fb59137

### Unmanaged artifact (5)

Installed, not named in `config/backends.yaml` or `config/portal.yaml`, no recipe.

- `hf.co/HauhauCS/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4_K_M` — FROM /Volumes/data01/ollama/models/blobs/sha256-bbef58c37ce88820be9d98b6437f1cf4bac890c947bd55fc7b68e22098574231.
- `hf.co/XHToken/Spark-X2.6-4B-GGUF:Q4_K_M` — FROM /Volumes/data01/ollama/models/blobs/sha256-91cb2811aebb47ac916aa619d27d4cdd7f4143106b7917accb8ead4cd7f5cbd9.
- `hf.co/mradermacher/OmniCoder-2-9B-GGUF:Q4_K_M` — FROM /Volumes/data01/ollama/models/blobs/sha256-4043e6d2eff5faeb3b49853ec90abefa49190cc7171787497420198ef2bace5d.
- `hf.co/unsloth/Qwen-AgentWorld-35B-A3B-GGUF:UD-Q4_K_XL` — FROM /Volumes/data01/ollama/models/blobs/sha256-106ebe66149eb4747b7f09022f6892c19ee251012183f8dcc45e983ced695a71. Source blob of the AgentWorld stand-in (`106ebe66…`).
- `qwen3-vl:4b-instruct-q4_K_M` — FROM /Volumes/data01/ollama/models/blobs/sha256-9a5751654a9a0fd2ddd372906dd815519ef041213e8b2e22a142fc073f4a8b7a.

## Backup / reseat tags (30)

Skipped before matching because the name ends with `-reseat-20261217` (`_RESEAT`). Not shown, not
classified against a recipe. They are the pre-restore copies from the recovery script. Count matches
the coverage line.

- `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx24k-reseat-20261217`
- `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx8k-reseat-20261217`
- `gemma4:26b-a4b-it-qat-ctx8k-hunt-reseat-20261217`
- `glm-4.7-flash:Q4_K_M-ctx24k-agentic-reseat-20261217`
- `glm-4.7-flash:Q4_K_M-ctx64k-agentic-reseat-20261217`
- `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf-ctx8k-reseat-20261217`
- `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf-reseat-20261217`
- `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0-ctx8k-reseat-20261217`
- `hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M-ctx8k-reseat-20261217`
- `hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M-reseat-20261217`
- `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:Q4_K_M-reseat-20261217`
- `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx32k-reseat-20261217`
- `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx8k-reseat-20261217`
- `hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M-reseat-20261217`
- `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx16k-reseat-20261217`
- `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx32k-reseat-20261217`
- `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-reseat-20261217`
- `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k-reseat-20261217`
- `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx32k-reseat-20261217`
- `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx96k-reseat-20261217`
- `huihui_ai/Qwen3.6-abliterated:27b-ctx32k-reseat-20261217`
- `huihui_ai/Qwen3.6-abliterated:27b-reseat-20261217`
- `huihui_ai/qwen3.5-abliterated:9b-ctx64k-reseat-20261217`
- `huihui_ai/qwen3.5-abliterated:9b-ctx8k-reseat-20261217`
- `huihui_ai/qwen3.5-abliterated:9b-reseat-20261217`
- `omnicoder2:9b-q4_k_m-ctx8k-reseat-20261217`
- `omnicoder2:9b-q4_k_m-reseat-20261217`
- `portal5/omnicoder2-9b:q4_K_M-ctx256k-reseat-20261217`
- `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k-reseat-20261217`
- `portal5/ornith15ab-35b:q4_K_M-ctx256k-reseat-20261217`

## Recipes with no served tag

The coverage line says 6. Four are the matcher misses above (the live tag exists under a name the
file does not derive). The other two have no installed tag. Both are LoRA create files whose `FROM`
is the UD Qwen3.8 base and whose `ADAPTER` is a local GGUF path:

- `qwen38-27b-opencode-lora-ctx32k.Modelfile`
- `qwen38-27b-pi-lora-ctx32k.Modelfile`

Not drift. Nothing to restore.

## Exemption logic against this inventory

| Rule | What the code does | What this inventory shows |
|---|---|---|
| Tongyi ×2 `_DRIFT_EXEMPT` | On `tier==drift`, prefix `exempt —` and keep `ok=True` | Fires on both. Missing lines are exactly the qwen3-coder renderer/parser. Correct. |
| Foundation-Sec `_DRIFT_EXEMPT` | Same, only when the row is drift | `:Q8_0-ctx8k` is `match`, so the entry does not fire. Correct for today's row. Stale as a permanent suppress: any future drift of this tag would also print exempt. The open HF weight `cd21e8db…` is the unpaired `:Q8_0` base, not this row. |
| `.preloss.` skipped in `_recipe_index` | `kat-coder-v2.5-dev-Q4_K_M.preloss.Modelfile` and `-ctx32k.preloss.Modelfile` are not candidates | The lost tags `kat-coder-v2.5-dev:Q4_K_M` and `-ctx32k` are not installed. Forcing the base preloss file against the installed bartowski base is `DRIFT` on sha `42cec5eb…` vs live `4221c26e…`, with no directive gap. That is the same stand-in class as AgentWorld, on a tag the preloss file does not name. The skip does not hide a live `kat-coder-v2.5-dev` tag. The bartowski ctx32k tag's real recipe is the non-preloss file in the matcher-miss table. |
| reseat suffix skip | Names ending `-reseat-20261217` are counted and not shown | 30 names, 0 of them paired. Gaston and Foundation-Sec ctx8k have copies; Tongyi does not. Correct. |
| no recipe | Counted, not a per-tag row | The count is right (75). It mixes parents, the four unbound recipes, the inkling skip, config-named tags with no file, and five unnamed pulls. |
| AgentWorld | No exemption | Printed as `DRIFT` for the lost sha only. That overstates "unintended" if the row is read without the recovery doc. The parameters match. |

## Provenance kept

- Recovery restored tags from `docs/MODEL_RECOVERY_20261217.md`. AgentWorld original `8ba0b6bf` and
  KAT original `42cec5eb` were not found on the avenues that doc could read. NAS was unread then and
  was not searched here.
- Tuning ledger (`docs/MODEL_TUNING_LEDGER_20261217.md`) is the pre-loss field record. Where it says
  a live tag differed on 2026-12-17 (Gaston renderer, Foundation-Sec weight, gemma hunt temperature),
  today's paired verdict is match or intact. This report does not reopen those restores.
- `config/modelfiles/*.preloss.Modelfile` stays the lost-original record. It is not a seated recipe.
- Reseat tags are the backups. They were not deleted and not compared.

## Recommended actions (not taken)

1. AgentWorld: keep `portal5/agentworld-35b:ud-q4_K_XL-ctx256k` on `106ebe66…`. Do not create from the recipe.
2. Tongyi ×2: leave the live tags without `RENDERER`/`PARSER qwen3-coder`.
3. Gaston ×2: leave the matching renderer pair in place. Do not force-fix.
4. LFM2.5-24B base and ctx96k: leave the raw template. The allow list is the reason.
5. Foundation-Sec: leave `:Q8_0-ctx8k` on `eaa07ba4…`. If the exemption stays, it will hide a later drift of that tag. The `:Q8_0` base still shows `cd21e8db…` and has no recipe.
6. Optional code-only follow-up, separate from any model edit: bind the four short recipe filenames, and decide whether AgentWorld's lost sha should be an exemption instead of `DRIFT`.

