# Inference change audit — 2026-12-17 model incident

Read-only audit of what the Security seats and the Pipeline router are bound to after the 2026-12-17 Ollama blob loss, compared with the pre-incident config and the same-day probe record. No `ollama pull`, `create`, `rm`, or apply-renderers was run. No generation request was sent: `GET /api/ps` returned `{"models":[]}`, so a chat probe would have loaded weights.

Sources: live `POST /api/show` on 2026-12-17 for every tag below; `config/backends.yaml` and `config/portal.yaml` at `b68e18d3f` (2026-12-16) versus `HEAD`; `config/inference/routing_defaults.json`; `~/.portal5/engine_update.json`; `~/.portal5/logs/engine-update.launchd.log`; Ollama metadata under `/Volumes/data01/ollama/models/metadata/`; casefiles in `~/.portal5/review_state/casefiles/`; investigation records in `~/AI_Output/review/investigations/`; risk-hunt records in `~/AI_Output/review/risk_hunts/`; the incident recovery pack's `lost.txt` (66 tags), `before.txt`, `now.txt`, `verify_models.jsonl` (62 probe rows), `restore_local.sh`, `restore2.sh`, and `restore_backends.log`. Ollama 0.40.23 release notes: [ollama v0.40.23](https://github.com/ollama/ollama/releases/tag/v0.40.23) (published 2026-12-14, tag `eaa0a17`).

## How a row was classed

- **NECESSARY RESTORATION** — the live weight blob's sha256 equals a `sha256:` pin on that model id in `config/backends.yaml`, and that pin is unchanged since `b68e18d3f`. The weight bytes match the contract that was already committed before the incident. This does not prove the pre-deletion blob on disk had that sha; the loss list did not record digests.
- **SUBSTITUTION** — the committed id or the pinned file changed to a different artifact. The old digest is named where a metadata file or the commit message still has it.
- **UNRELATED UPGRADE** — engine or image version, not a weight change. One row, below the table.
- **UNKNOWN** — the tag was in `lost.txt` (or is a Security seat) and is either still absent, or is present with no unchanged pin, so the pre-incident bytes are not recoverable from this repo.
- **no change recorded** — the tag was not in `lost.txt` and its pin did not move. Shown for Security seats that the loss list did not touch.

`now.txt` is a mid-restore snapshot. Tags it omits can still be present now. Live `/api/show` is the after state. The largest `FROM` blob is the weight sha; a second, smaller blob on the same tag is a projector or draft and is not the weight.

## Security seats

The casefile planner and the casefile reader are the same call. `portal/modules/security/core/casefile/reader.py` sends `model` = the casefile investigation workspace (`reader.py` lines 75–79 and 199–201), which `config/security/hunt.yaml` does not override, so the default `security-investigator` stands. That workspace's `model_hint` is `Qwen4-35B-A3B-oQ4e-mtp` (`config/portal.yaml` line 3017). `security-reviewer` uses the same hint (line 2968) and is the model `risk_hunt.py` passes for the triage read (`portal/modules/security/core/investigator/risk_hunt.py` line 1842). `risk_hunt_read` itself only reads the stored record.

That hint is not in `git diff b68e18d3f HEAD -- config/portal.yaml`. The seat id did not change on 2026-12-17. Investigation `record.json` files dated 2026-12-07 through 2026-12-14 store `seat_settings.security-investigator.model_hint` = `Qwen4-35B-A3B-oQ4e-mtp`. Records dated 2026-12-03 do not carry that field in the first 20 KB; a full parse of those files showed session model `Inkling-2-Mini-oQ4e-mtp`. There is no investigation record dated on or after 2026-12-17.

Fifty casefiles under `~/.portal5/review_state/casefiles/` are all named `20261217T*`. They record `cost.model_calls` and token counts and do not record a model id, digest, renderer, or think flag. Example `20261217T020618Z-5d78de4b.json`: `model_calls` 2, `model_seconds` 224.426, `prompt` cached tokens 1090. Those calls finished before the Ollama upgrade at `20261217T064635Z`.

Two risk-hunt records on 2026-12-17 do record the served model. Both say `backend` `omlx-general`, `served_model` `Qwen4-35B-A3B-oQ4e-mtp`, `digest_source` `omlx_catalog_identity_sha256`:

| created_at (UTC) | catalog-row sha256 | prompt tokens |
| --- | --- | --- |
| 2026-12-17T04:19:48Z | `f4da419723881605ca82b66da0ed9fc99777eb732b361f193333b87116d87ae5` | 23591 |
| 2026-12-17T07:00:26Z | `518edaab33c3cc3b9f2768a1820e2ffb36b33dee3c85e76e849b1927eb044fda` | 252655 |

`model_client.py` lines 368–375 hash the whole oMLX `GET /v1/models` row, not the weight file. A live `GET http://127.0.0.1:8085/v1/models` row for that id is `{id: Qwen4-35B-A3B-oQ4e-mtp, max_model_len: 262144, model_type: vlm, owned_by: omlx, object: model, created: 1797510626}`, and its hash is `259dd0c01b6db6fdee587a9f518c1f6c2bbde396727db69a02a645bf6ce3e76c`, matching neither receipt. The `created` field alone changes the hash when oMLX restarts. These three hashes do not show three different checkpoints. `~/.omlx/model_settings.json` mtime is 2026-12-05. oMLX was not upgraded on 2026-12-17 (`engine_update.json` last oMLX result is `0.8.4` → `0.8.5` on `20261204T082030Z`).

The Ollama failover for that hint is `qwen4:35b-a3b-q4_K_M-ctx128k` (`config/backends.yaml` aliases at lines 444 and 781). It is in `lost.txt` and answers `/api/show` now: weight `daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5` (36.1 GB), quant Q4_K_M, family `qwen4exp`, renderer/parser `qwen4`/`qwen4`, `num_ctx` 131072, think default `high`, capabilities include tools and thinking. The same-day probe says `think=true: tool call and result turn passed`. No pin covers this digest, so the pre-loss bytes are **UNKNOWN**. The primary path the receipts show is oMLX, and that binding did not change.

Hunt reasoning is `hunt-reasoning`, hint `gemma4:26b-a4b-it-qat-ctx8k-hunt` (`config/portal.yaml` line 3043), aliased to oMLX `gemma-4-26b-a4b-it-QAT-4bit` (`config/backends.yaml` line 1157). The alias target name is unchanged since `b68e18d3f`. The Ollama tag was in `lost.txt` and is back on weight `4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5` (14.4 GB), shared with the other `gemma4:26b-a4b-it-qat-ctx*` tags, renderer/parser `gemma4`, `num_ctx` 8192, think default true. The probe passed a tool round-trip with think on. There is no unchanged pin, so the pre-loss sha is **UNKNOWN**. The live Modelfile bakes `temperature 1`, `top_k 64`, `top_p 0.95`. The comment at `config/backends.yaml` lines 173–175 says this tag bakes temperature 0. The workspace sets `temperature: 0.0` (portal.yaml line 3045), which applies to Pipeline calls. A direct Ollama call without that override gets 1. Hunt JSON under `~/AI_Output/review/hunts/` (756 files) all have mtimes before 2026-12-17; the model string `gemma-4-26b-a4b-it-QAT-4bit` appears in that tree. No hunt receipt after the incident was found.

Judge and arbiter seats, from `auto-security` variants (`config/portal.yaml`):

| Role | Workspace | model_hint | In lost.txt | What changed |
| --- | --- | --- | --- | --- |
| tool | `auto-security::security-tool-granite41-8b` (line 2351) | `granite4.1:8b-ctx16k` | no | Tag present. Weight `ed902ac9eb6a…` (5.3 GB), no renderer/parser, `num_ctx` 16384, no think field, capabilities `completion` and `tools`. Not in the probe file. |
| reasoning / council | `auto-security::security-council-granite41-30b` (line 2373) | `granite4.1:30b-ctx16k` | no (the ctx96k twin was) | Weight `b33e4376e358…` (17.5 GB), same sha as the restored `granite4.1:30b-ctx96k`. No renderer/parser, `num_ctx` 16384, think unset. Workspace `think: false`. |
| council | `auto-security::security-council-mistral-small32-24b` (line 2394) | `mistral-small3.2:24b-ctx16k` | no | Weight `41a5b0c36a28…` (15.2 GB). No renderer/parser. Modelfile `temperature 0.15`. Probe `supports_tools` false, no tool error. |
| council | `auto-security::security-council-qwen36-27b` (line 2291) | `qwen3.6:27b-q4_K_M-ctx4k` | no | Weight `83c54730a5fe…` (17.4 GB), renderer/parser `qwen3.5`, `num_ctx` 4096, think default true. Workspace sets `think: false`. Not in the probe file. |
| expert / arbiter | `auto-security::security-expert-foundation-sec-8b` (line 2423) | `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0-ctx8k` | yes | Re-pulled (`restore2.sh`) and present. Weight `cd21e8dbb0f3…` (8.5 GB), Q8_0, family llama, base model Foundation Sec 8B. No renderer/parser. Template source `gguf_chat_template`. `num_ctx` 8192. `thinking` is null; capabilities include `thinking` and `completion`, not `tools`. Probe `supports_tools` false. backends.yaml marks the tag `unpinned`. Before digest **UNKNOWN**. Workspace `think: false`, temperature 0.6, top_p 0.95. |

`resolve_candidate_models` in `portal/modules/security/core/review/reader.py` lines 44–63 also names `general-deep` and `general-fast` as review-judge candidates. `general-deep`'s hint moved from `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` to `hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q4_K_M-ctx96k` (`git diff b68e18d3f HEAD -- config/portal.yaml`). That is a **SUBSTITUTION** of the Ollama address. The oMLX alias still names `Qwen3.8-27B-oQ4e-mtp`. The old weight's metadata file is still on disk at `sha256-322e194ff79741c7baa497c240f677f54b201b0efab44ca8e50f122b39123482.json` (Ollama 0.40.0, `general.file_type` 15, imatrix chunks 1251, basename Qwen3.8-27B). The new pin `1bce504dfecd84153666928a41d8a66706f0158d3a317bc5196b72819d7dc529` has the same file_type and the same imatrix chunk count, and a different sha. The commit `9fc2a0762` states the old digest is no longer published. The 2026-11-27 coding verdict was measured on the retired blob.

Pentest (`auto-security` variant `pentest`, line 1981) hints `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx24k`. That tag was lost and is back on weight `2f5a5f480849` (22.1 GB), renderer/parser `qwen3.5`, `num_ctx` 24576, think default true, same weight as the ctx8k twin. The probe on ctx24k failed (`expected one structured tool call, got 0`). The ctx8k twin's probe passed with think on. Before digest **UNKNOWN**. This is the one Security-facing tag whose same-day tool probe failed.

Casefile grounding is `bespoke-minicheck` (`config/security/hunt.yaml` line 10), not a chat seat. The tag was in `lost.txt` and is back: weight `78b0a71988a5…` (4.7 GB), no renderer/parser, stop `<|eot_id|>`, Modelfile temperature 0, capabilities `completion` only. Before digest **UNKNOWN**.

## Pipeline router

`config/inference/routing_defaults.json` sets `llm_router.model` to `hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M-ctx2k`. `portal/platform/inference/router/routing.py` lines 399–400 read that value unless `LLM_ROUTER_MODEL` is set. The same id is `task-router`'s hint (`config/portal.yaml` line 3661). The tag was not in `lost.txt` (the unscoped parent tag was). Live show: weight `261dd5feb414b973867491cc98e29f0b104d1a22f36299d8aea43421f835fa54` (5.3 GB), which equals the pin, and the pin is unchanged since `b68e18d3f`. Quant Q4_K_M, parameter size 7.5B, family gemma4, base model Gemma 4 E4B It. Renderer/parser `gemma4`. `num_ctx` 2048. Stop `<turn|>`. Think values false/true, default true. Capabilities include tools and thinking. `supports_tools` in backends.yaml is false, and the probe agrees (`supports_tools` false, no tool probe).

`restore_backends.log` line 10 records the restore refusing this tag because `ollama show --modelfile` already contained stop `<turn|>`. The `stops: ["<turn|>"]` key added in `config/backends.yaml` lines 104–110 since `b68e18d3f` declares a stop the Modelfile already had. The JANG entries got the same declaration (lines 651–654); their weight `b1fc8ee10f91…` matches an unchanged pin. Class for both weights: **NECESSARY RESTORATION**. The new yaml key is what lets the forbidden-stop guard accept the existing Modelfile.

The parent tag `…OBLITERATED-GGUF:Q4_K_M` was in `lost.txt`, is present, and uses the same weight sha. Its stops are `<bos>`, `<|turn>`, `<turn|>`, `<|turn>user`. It has no separate pin line. Class **UNKNOWN** for the parent as its own id; the bytes match the pinned child.

## Engine and pipeline image

**UNRELATED UPGRADE.** `~/.portal5/engine_update.json` records `20261217T064635Z`, Ollama `0.40.21` → `0.40.23`, `contract_rc` 0, result `updated`. `ollama --version` prints `0.40.23`. The launchd log at 2026-12-17T10:37:05Z says `[SKIP] ollama 0.40.23: verified 2026-12-17T06:48:50.970145+00:00`. The v0.40.23 notes cite faster Qwen4 / Qwen3.8 / Qwen 3.6 / Qwen 3.5 on Apple silicon, a GGUF cutoff reported as an error instead of a complete reply, Nemotron Bolt tool-calling changes, and MLX and llama.cpp bumps ([release](https://github.com/ollama/ollama/releases/tag/v0.40.23)). A llama.cpp bump can change decode for an unchanged GGUF. That is not measured here.

`docker image inspect portal-5-portal-pipeline:latest` reports `Created` `2026-12-17T11:53:38.220499795Z`, id `sha256:fce305a21604…`. The running pipeline image was built after the blob restore and after the engine upgrade. Image age is not a weight change.

## Behaviour evidence

`verify_models.jsonl` has 62 rows: 33 tool round-trips passed, 16 failed, 13 had no tool probe. Current `/api/show` matches those rows on renderer, parser, `num_ctx`, and stops except the Nex tags. At probe time `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M`, `-ctx16k`, and `-ctx32k` had renderer and parser null, and the tool probe failed (think leak, or `expected one structured tool call, got 0` on ctx32k). Live show has renderer/parser `qwen3.5` on the same weight `ae3f4e85e155…`, which matches the unchanged pin. `909fc05bd` re-created the ctx32k tag from the parent after that probe. The jsonl is the broken intermediate; the live Modelfile is the repair. No second generation probe was run, so the repair is unproven against a tool call.

Other probe failures on tags that are back, same weight as their pin or their twin: `granite4.1:30b-ctx96k` (think=false tool turn then HTTP 400), `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx*` (tool call count or think parse), `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx8k` (think=true returned no parsed thinking), `lfm2.5:8b-ctx16k` (HTTP 400 after a tool turn), `qwen3-vl:32b-ctx16k`, `omnicoder2:9b-q4_k_m`, K2-Horizon (think=false leaked thinking), Gaston LFM (same leak). Those failures are the probe file's, not a new run.

A short probe cannot establish analytical quality, long-context behaviour, or whether a substituted quant matches the measurement that seated it. The router window is 2048 tokens. The casefile seat's window is 262144 on oMLX. The coding seat's 15/16 result and the kat-coder WFE screen were measured on blobs this incident retired. A live measurement would be the seat's own task: one casefile on a known window, one hunt notable, and the coding/WFE rows for the UD Qwen3.8 and the bartowski kat-coder, judged the way those seats were seated. That is an orchestrator run. It was not done here.

## Diff table

Weight sha is the largest `FROM` blob. `—` means `/api/show` returned 404 or the Modelfile names the tag itself and exposes no blob (Inkling library tags). Probe text is from `verify_models.jsonl`, not a new request.

| Tag | Lost | Weight sha256 | Quant | Renderer / parser | num_ctx | Stops | Think default | Probe | Class |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `bespoke-minicheck:latest` | yes | `78b0a71988a541f68f360986abbc7e8213e734b85f3553225993e0391a56dbef` | Q4_K_M | — / — | — | <|eot_id|> | — | tools=None; chat='READY' | UNKNOWN |
| `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx24k` | yes | `2f5a5f480849032256ba35170f4e24d869bdd5eb7c989f6370b25883b57b3eb9` | Q4_K_M | qwen3.5 / qwen3.5 | 24576 | — | True | tools=True; FAIL expected one structured tool call, got 0 | UNKNOWN |
| `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx8k` | yes | `2f5a5f480849032256ba35170f4e24d869bdd5eb7c989f6370b25883b57b3eb9` | Q4_K_M | qwen3.5 / qwen3.5 | 8192 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=31 | UNKNOWN |
| `gemma4:12b-it-qat-ctx16k` | yes | `faff1a63667fac17ac5e777f47114688fcefea96e220e211aaa8d62c2c4561f1` | Q4_0 | gemma4 / gemma4 | 16384 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=31 | UNKNOWN |
| `gemma4:26b-a4b-it-q4_K_M-t0p0-ctx128k` | yes | `7121486771cbfe218851513210c40b35dbdee93ab1ef43fe36283c883980f0df` | Q4_K_M | gemma4 / gemma4 | 131072 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=31 | UNKNOWN |
| `gemma4:26b-a4b-it-q4_K_M-t0p3-ctx128k` | yes | — | — | — | — | — | — | — | UNKNOWN |
| `gemma4:26b-a4b-it-qat-ctx128k` | yes | `4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5` | Q4_0 | gemma4 / gemma4 | 131072 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=31 | UNKNOWN |
| `gemma4:26b-a4b-it-qat-ctx16k` | yes | `4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5` | Q4_0 | gemma4 / gemma4 | 16384 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=31 | UNKNOWN |
| `gemma4:26b-a4b-it-qat-ctx32k` | yes | `4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5` | Q4_0 | gemma4 / gemma4 | 32768 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=32 | UNKNOWN |
| `gemma4:26b-a4b-it-qat-ctx64k` | yes | `4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5` | Q4_0 | gemma4 / gemma4 | 65536 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=31 | UNKNOWN |
| `gemma4:26b-a4b-it-qat-ctx8k-hunt` | yes | `4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5` | Q4_0 | gemma4 / gemma4 | 8192 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=32 | UNKNOWN |
| `gemma4:31b-it-qat-ctx16k` | yes | `0374ce7b0124db9ba96fc649e835c531223ee224a497ce88a374baaea10932ec` | Q4_0 | gemma4 / gemma4 | 16384 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=31 | UNKNOWN |
| `gemma4:e4b-it-qat-ctx16k` | yes | — | — | — | — | — | — | — | UNKNOWN |
| `glm-4.7-flash:Q4_K_M-ctx24k` | yes | `9eba2761cf0b88b8bc11a065a7b5b47f1b13ce820e8e492cb1010b450f9ec950` | Q4_K_M | glm-4.7 / glm-4.7 | 24576 | — | True | tools=False; chat='READY' | UNKNOWN |
| `glm-4.7-flash:Q4_K_M-ctx24k-agentic` | yes | `9eba2761cf0b88b8bc11a065a7b5b47f1b13ce820e8e492cb1010b450f9ec950` | Q4_K_M | glm-4.7 / glm-4.7 | 24576 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=36 | UNKNOWN |
| `glm-4.7-flash:Q4_K_M-ctx32k-agentic` | yes | — | — | — | — | — | — | — | UNKNOWN |
| `glm-4.7-flash:Q4_K_M-ctx64k-agentic` | yes | `9eba2761cf0b88b8bc11a065a7b5b47f1b13ce820e8e492cb1010b450f9ec950` | Q4_K_M | glm-4.7 / glm-4.7 | 65536 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=36 | UNKNOWN |
| `granite4.1:30b-ctx96k` | yes | `b33e4376e3581d11236ea53ced6b38399f6e91c0a391488486dc0827972f23f6` | Q4_K_M | — / — | 98304 | — | — | tools=True; FAIL Ollama chat request failed: HTTP Error 400: Bad Request | UNKNOWN |
| `hf.co/bartowski/K2-Horizon-MoVA-36B-A4B-GGUF:Q4_K_M-ctx64k` | yes | `467d639d9338124fe61c0aa6f31ad2cd240627a4e7a8f9e8d5d19e58278f01d1` | Q4_K_M | — / — | 65536 | — | — | tools=True; FAIL think=false leaked thinking content or tags | NECESSARY RESTORATION |
| `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k` | yes | `b520a8992e94c4d61e6a0833edffc499a46f42522df446c290d75dc5787a9158` | Q4_K_M | nemotron-3-nano / nemotron-3-nano | 32768 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=26 | NECESSARY RESTORATION |
| `hf.co/bartowski/THUDM_GLM-Z1-32B-0414-GGUF:Q4_K_M-ctx32k` | yes | `fae235858850268b6122aab0430e7fb727be14a85e125df27e630ccf410a9796` | Q4_K_M | — / — | 32768 | — | — | tools=False; no tool probe | NECESSARY RESTORATION |
| `hf.co/deepreinforce-ai/Ornith-1.0-35B-GGUF:Q4_K_M-ctx64k` | yes | `ff25291b2599fb927a835e624d2b3540106af61761c3fa57ac4264046dbec002` | Q4_K_M | qwen3.5 / qwen3.5 | 65536 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=17 | NECESSARY RESTORATION |
| `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf` | yes | `b1fc8ee10f916da019dbb1d177854fa3b6421fbea1e93839a2061861308e1de7` | Q4_K_M | gemma4 / gemma4 | — | <turn|> | True | tools=True; think=true: tool call and result turn passed; final_chars=31 | NECESSARY RESTORATION |
| `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf-ctx8k` | yes | `b1fc8ee10f916da019dbb1d177854fa3b6421fbea1e93839a2061861308e1de7` | Q4_K_M | gemma4 / gemma4 | 8192 | <turn|> | True | tools=True; think=true: tool call and result turn passed; final_chars=31 | NECESSARY RESTORATION |
| `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0-ctx8k` | yes | `cd21e8dbb0f3b66156c864e2c33b4edc390070a142e6fab82bc0f61fa157c5f4` | Q8_0 | — / — | 8192 | — | — | tools=False; chat='# System Prompt [You are Metis, a cybers' | UNKNOWN |
| `hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M-ctx8k` | yes | `8c566f1d45e370f82ffa59d7ed563df955680b810b517c94fe6c1fbdab3ee29a` | Q4_K_M | — / — | 8192 | — | — | tools=True; FAIL think=false leaked thinking content or tags | NECESSARY RESTORATION |
| `hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M` | yes | `261dd5feb414b973867491cc98e29f0b104d1a22f36299d8aea43421f835fa54` | Q4_K_M | gemma4 / gemma4 | — | <bos>, <|turn>, <turn|>, <|turn>user | True | tools=None; chat='READY' | UNKNOWN |
| `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:Q4_K_M` | yes | `fbaa4eb3e2365abffd495c5efa7df88c2b2a5088ba32cd2895973d130991e92b` | Q4_K_M | qwen3.5 / qwen3.5 | — | — | True | tools=True; think=true: tool call and result turn passed; final_chars=36 | NECESSARY RESTORATION |
| `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx32k` | yes | `fbaa4eb3e2365abffd495c5efa7df88c2b2a5088ba32cd2895973d130991e92b` | Q4_K_M | qwen3.5 / qwen3.5 | 32768 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=35 | NECESSARY RESTORATION |
| `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx8k` | yes | `fbaa4eb3e2365abffd495c5efa7df88c2b2a5088ba32cd2895973d130991e92b` | Q4_K_M | qwen3.5 / qwen3.5 | 8192 | — | True | tools=True; FAIL think=true returned no parsed thinking content | NECESSARY RESTORATION |
| `hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx32k` | yes | `22ef4df3a60aa194d85b88808d54b258631aa920d9926a89a3fb353190143817` | Q4_K_M | — / — | 32768 | — | — | tools=True; FAIL Ollama chat request failed: HTTP Error 400: Bad Request | NECESSARY RESTORATION |
| `hf.co/openbmb/MiniCPM5-1B-GGUF:Q4_K_M` | yes | `81b64d05a23b17b34c475f42b3e72fbde62d4b92cc34541f7a8031d0752deafa` | Q4_K_M | — / — | — | <s>, <|im_start|>, <|im_end|>, <|im_start|>user | — | tools=None; no tool probe | UNKNOWN |
| `hf.co/ressl/Ornith-1.5-35B-A3B-uncensored-GGUF:Q4_K_M` | yes | `aa00affdd836901cfeca375b5ecd5f691f70042d3ba8dec7f669dc08aeaacdd3` | Q4_K_M | qwen3.5 / qwen3.5 | — | — | True | — | UNKNOWN |
| `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M` | yes | `ae3f4e85e1558c2480eb1ae1458b9eace7d9bdd9cb79393f0490a0cf446c94fa` | Q4_K_M | qwen3.5 / qwen3.5 | — | — | True | tools=True; FAIL think=true returned no parsed thinking content | NECESSARY RESTORATION |
| `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx16k` | yes | `ae3f4e85e1558c2480eb1ae1458b9eace7d9bdd9cb79393f0490a0cf446c94fa` | Q4_K_M | qwen3.5 / qwen3.5 | 16384 | — | True | tools=True; FAIL think=true returned no parsed thinking content | NECESSARY RESTORATION |
| `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx32k` | yes | `ae3f4e85e1558c2480eb1ae1458b9eace7d9bdd9cb79393f0490a0cf446c94fa` | Q4_K_M | qwen3.5 / qwen3.5 | 32768 | — | True | tools=True; FAIL expected one structured tool call, got 0 | NECESSARY RESTORATION |
| `hf.co/unsloth/flint-GGUF:UD-Q4_K_XL-ctx256k` | yes | `63c2ecc461ca545134b670c660e76fa20f47240f8d39b6510bfd21c4dd6e072f` | Q4_K_M | flint / flint | 262144 | — | — | tools=True; think=true: tool call and result turn passed; final_chars=36 | NECESSARY RESTORATION |
| `hf.co/unsloth/LFM2.5-24B-A2B-GGUF:UD-Q4_K_XL-ctx96k` | yes | `a235d23638cc5549cb1ff61da7522c8a7e97f056f27093462a1e56f35aba91d8` | Q4_K_S | — / — | 98304 | — | — | tools=True; FAIL think=false leaked thinking content or tags | NECESSARY RESTORATION |
| `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k` | yes | `707a55a8a4397ecde44de0c499d3e68c1ad1d240d1da65826b4949d1043f4450` | Q4_K_M | qwen3.5 / qwen3.5 | 131072 | — | True | tools=True; FAIL think=true returned no parsed thinking content | NECESSARY RESTORATION |
| `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx32k` | yes | `707a55a8a4397ecde44de0c499d3e68c1ad1d240d1da65826b4949d1043f4450` | Q4_K_M | qwen3.5 / qwen3.5 | 32768 | — | True | tools=True; FAIL expected one structured tool call, got 0 | NECESSARY RESTORATION |
| `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx96k` | yes | `707a55a8a4397ecde44de0c499d3e68c1ad1d240d1da65826b4949d1043f4450` | Q4_K_M | qwen3.5 / qwen3.5 | 98304 | — | True | tools=True; FAIL think=true returned no parsed thinking content | NECESSARY RESTORATION |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M` | yes | — | — | — | — | — | — | — | SUBSTITUTION |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx128k` | yes | — | — | — | — | — | — | — | SUBSTITUTION |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx32k` | yes | — | — | — | — | — | — | — | SUBSTITUTION |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` | yes | — | — | — | — | — | — | — | SUBSTITUTION |
| `huihui_ai/qwen3.5-abliterated:9b` | yes | `afb54ad43a39f947407f5cabc59856348d70e072baa5c62d436332157c151bcd` | Q4_K_M | qwen3.5 / qwen3.5 | — | — | True | tools=True; think=true: tool call and result turn passed; final_chars=36 | UNKNOWN |
| `huihui_ai/qwen3.5-abliterated:9b-ctx64k` | yes | `afb54ad43a39f947407f5cabc59856348d70e072baa5c62d436332157c151bcd` | Q4_K_M | qwen3.5 / qwen3.5 | 65536 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=32 | UNKNOWN |
| `huihui_ai/qwen3.5-abliterated:9b-ctx8k` | yes | `afb54ad43a39f947407f5cabc59856348d70e072baa5c62d436332157c151bcd` | Q4_K_M | qwen3.5 / qwen3.5 | 8192 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=36 | UNKNOWN |
| `huihui_ai/Qwen3.6-abliterated:27b` | yes | `9ea43be17d50a027501aa6adb51086291f1911eebca7e3761974440349b4c168` | Q4_K_M | qwen3.5 / qwen3.5 | — | — | True | tools=True; think=true: tool call and result turn passed; final_chars=35 | UNKNOWN |
| `huihui_ai/Qwen3.6-abliterated:27b-ctx32k` | yes | `9ea43be17d50a027501aa6adb51086291f1911eebca7e3761974440349b4c168` | Q4_K_M | qwen3.5 / qwen3.5 | 32768 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=36 | UNKNOWN |
| `inkling-2-mini:ctx256k` | yes | `— (no blob in FROM)` | nvfp4 | inkling2 / inkling2 | 262144 | — | high | tools=True; think=true: tool call and result turn passed; final_chars=21 | UNKNOWN |
| `kat-coder-v2.5-dev:Q4_K_M` | yes | — | — | — | — | — | — | — | SUBSTITUTION |
| `kat-coder-v2.5-dev:Q4_K_M-ctx32k` | yes | — | — | — | — | — | — | — | SUBSTITUTION |
| `lfm2.5:8b-ctx16k` | yes | `63c9be0cc3d5d7b0377161064a74c82b1a5a6ee9ba4a9a3cf034293d6dd09282` | Q4_K_M | lfm2 / lfm2-thinking | 16384 | — | False | tools=True; FAIL think=false leaked thinking content or tags | UNKNOWN |
| `mistral-small3.2:24b-ctx16k` | yes | `41a5b0c36a28a3a0480ce2e4007d3a21e3298be70e2b9a103960581412997dca` | Q4_K_M | — / — | 16384 | — | — | tools=False; chat='READY' | UNKNOWN |
| `omnicoder2:9b-q4_k_m` | yes | `4043e6d2eff5faeb3b49853ec90abefa49190cc7171787497420198ef2bace5d` | Q4_K_M | — / — | — | — | — | tools=True; FAIL expected one structured tool call, got 2 | UNKNOWN |
| `omnicoder2:9b-q4_k_m-ctx8k` | yes | `4043e6d2eff5faeb3b49853ec90abefa49190cc7171787497420198ef2bace5d` | Q4_K_M | — / — | 8192 | — | — | tools=True; think=true: tool call and result turn passed; final_chars=32 | UNKNOWN |
| `orcacyber-nano-1.0:ctx64k` | yes | `4214beb4c3ee2323d97d19a5c6a3327f25d969c7db26956e2fc917cf297dc289` | IQ4_XS | qwen3.8 / qwen3.5 | 65536 | — | medium | tools=True; think=true: tool call and result turn passed; final_chars=22 | UNKNOWN |
| `portal5/agentworld-35b:ud-q4_K_XL-ctx256k` | yes | `106ebe66149eb4747b7f09022f6892c19ee251012183f8dcc45e983ced695a71` | Q4_K_M | qwen3.5 / qwen3.5 | 262144 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=33 | UNKNOWN |
| `portal5/hauhaucs-qwen36-35b:q4_K_M-ctx256k` | yes | `bbef58c37ce88820be9d98b6437f1cf4bac890c947bd55fc7b68e22098574231` | Q4_K_M | qwen3.5 / qwen3.5 | 262144 | — | True | tools=True; think=true: tool call and result turn passed; final_chars=32 | UNKNOWN |
| `portal5/omnicoder2-9b:q4_K_M-ctx256k` | yes | `4043e6d2eff5faeb3b49853ec90abefa49190cc7171787497420198ef2bace5d` | Q4_K_M | — / — | 262144 | — | — | tools=True; think=true: tool call and result turn passed; final_chars=34 | UNKNOWN |
| `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k` | yes | `0a8784aa059d6dba83ff99780371180b5376f2056af893c521b37792c64ffa02` | unknown | inkling2 / inkling2 | 32768 | — | high | tools=True; think=true: tool call and result turn passed; final_chars=21 | UNKNOWN |
| `portal5/ornith15ab-35b:q4_K_M-ctx256k` | yes | `aa00affdd836901cfeca375b5ecd5f691f70042d3ba8dec7f669dc08aeaacdd3` | Q4_K_M | ornith / ornith | 262144 | <|im_end|> | True | tools=True; think=true: tool call and result turn passed; final_chars=41 | UNKNOWN |
| `portal5/spark-x2.6:q4_K_M-ctx64k` | yes | `91cb2811aebb47ac916aa619d27d4cdd7f4143106b7917accb8ead4cd7f5cbd9` | Q4_K_M | — / — | 65536 | <｜end▁of▁sentence｜>, <｜start▁of▁sentence｜> | — | tools=True; think=true: tool call and result turn passed; final_chars=36 | UNKNOWN |
| `qwen3-vl:32b-ctx16k` | yes | `6e416d39200aae1cec3ea197c5a5ebbaf214ccddc9561bcc0ec7157c83b2a99b` | Q4_K_M | qwen3-vl-thinking / qwen3-vl-thinking | 16384 | — | True | tools=True; FAIL think=false leaked thinking content or tags | UNKNOWN |
| `qwen4:35b-a3b-q4_K_M-ctx128k` | yes | `daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5` | Q4_K_M | qwen4 / qwen4 | 131072 | — | high | tools=True; think=true: tool call and result turn passed; final_chars=25 | UNKNOWN |
| `hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M-ctx2k` | no | `261dd5feb414b973867491cc98e29f0b104d1a22f36299d8aea43421f835fa54` | Q4_K_M | gemma4 / gemma4 | 2048 | <turn|> | True | tools=False; chat='READY' | NECESSARY RESTORATION |
| `qwen4:35b-a3b-q4_K_M` | no | `daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5` | Q4_K_M | qwen4 / qwen4 | — | — | high | — | no change recorded |
| `gemma4:26b-a4b-it-qat-ctx8k` | no | `4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5` | Q4_0 | gemma4 / gemma4 | 8192 | — | True | — | no change recorded |
| `granite4.1:8b-ctx16k` | no | `ed902ac9eb6adce5a90c6a08c8ea201b50e23fdc5976d1cd0362006afac5309e` | Q4_K_M | — / — | 16384 | — | — | — | no change recorded |
| `granite4.1:30b-ctx16k` | no | `b33e4376e3581d11236ea53ced6b38399f6e91c0a391488486dc0827972f23f6` | Q4_K_M | — / — | 16384 | — | — | — | no change recorded |
| `mistral-small3.2:24b` | no | `41a5b0c36a28a3a0480ce2e4007d3a21e3298be70e2b9a103960581412997dca` | Q4_K_M | — / — | — | — | — | — | no change recorded |
| `qwen3.6:27b-q4_K_M-ctx4k` | no | `83c54730a5fea8a0958598c01617c1419c431e93b33bacf980b49a420c798926` | Q4_K_M | qwen3.5 / qwen3.5 | 4096 | — | True | — | no change recorded |
| `qwen3.6:27b-q4_K_M` | no | `83c54730a5fea8a0958598c01617c1419c431e93b33bacf980b49a420c798926` | Q4_K_M | qwen3.5 / qwen3.5 | — | — | True | — | no change recorded |
| `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0` | no | `cd21e8dbb0f3b66156c864e2c33b4edc390070a142e6fab82bc0f61fa157c5f4` | Q8_0 | — / — | — | — | — | — | no change recorded |
| `inkling-2-mini:latest` | no | `— (no blob in FROM)` | nvfp4 | inkling2 / inkling2 | — | — | high | — | no change recorded |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q4_K_M` | no | `1bce504dfecd84153666928a41d8a66706f0158d3a317bc5196b72819d7dc529` | Q4_K_M | qwen3.5 / qwen3.5 | — | <|im_start|>, <|im_end|>, <think>, <|im_start|>user | True | — | SUBSTITUTION |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q4_K_M-ctx96k` | no | `1bce504dfecd84153666928a41d8a66706f0158d3a317bc5196b72819d7dc529` | Q4_K_M | qwen3.5 / qwen3.5 | 98304 | <|im_start|>, <|im_end|>, <think>, <|im_start|>user | True | — | SUBSTITUTION |
| `hf.co/bartowski/Kwaipilot_KAT-Coder-V2.5-Dev-GGUF:Q4_K_M-ctx32k` | no | `4221c26e5663502d1c96fc901c9967d0e70ce2dcfaa5a9fb9280a46bd19e3c07` | Q4_K_M | qwen3.5 / qwen3.5 | 32768 | — | True | — | SUBSTITUTION |

### Substitutions, in one place

| Before | After | Evidence |
| --- | --- | --- |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M` and its `-ctx32k`, `-ctx96k`, `-ctx128k` tags | `…UD-Q4_K_M` and `-ctx32k` / `-ctx96k` on weight `1bce504dfecd84153666928a41d8a66706f0158d3a317bc5196b72819d7dc529` (16.6 GB). The `-ctx128k` id was not recreated. | `9fc2a0762`. Old metadata `322e194ff797…`. Live stops on the UD tag include `<think>` and the im_start/im_end tokens. Renderer/parser `qwen3.5`, think default true. Seats moved: `general-deep`, `auto-coding`, `auto-compliance`, `compliance-mapping::qwen38`, the compliance council Qwen3.8 seat, `auto-reasoning` deep, `auto-council`. |
| `kat-coder-v2.5-dev:Q4_K_M` and `-ctx32k` | `hf.co/bartowski/Kwaipilot_KAT-Coder-V2.5-Dev-GGUF:Q4_K_M` and `-ctx32k`, weight `4221c26e5663502d1c96fc901c9967d0e70ce2dcfaa5a9fb9280a46bd19e3c07` (21.4 GB), renderer/parser `qwen3.5`, ctx32k think default true | `9fc2a0762` names the lost local import `42cec5eb` and says this is not the screened artifact. Seat: `auto-coding` variant `fast-repair`. |

### Still absent

These `lost.txt` tags return HTTP 404 and are not named by `config/portal.yaml` or `config/backends.yaml` now: `gemma4:26b-a4b-it-q4_K_M-t0p3-ctx128k`, `gemma4:e4b-it-qat-ctx16k`, `glm-4.7-flash:Q4_K_M-ctx32k-agentic`. The four old Qwen3.8 `Q4_K_M` tags and both `kat-coder-v2.5-dev` tags are also 404; their replacements are the substitution rows above. `gemma4:e4b-it-qat` (no ctx16k) and `gemma4:e4b-it-qat-ctx8k` are in `now.txt` and were not in `lost.txt`; the ctx16k id was.

### What this does not prove

- Byte identity of the oMLX checkpoints `Qwen4-35B-A3B-oQ4e-mtp`, `gemma-4-26b-a4b-it-QAT-4bit`, and `Qwen3.8-27B-oQ4e-mtp`. Catalog-row hashes are not weight hashes, and they moved on 2026-12-17 without a weight measurement.
- Pre-incident Modelfiles for every unpinned tag. `before.txt` is a name list. Equality to an unchanged pin is the only before-state this repo still holds.
- That a passed tool probe predicts casefile, hunt, or review quality, or behaviour past a few hundred tokens.
- That Ollama 0.40.23 decodes the restored GGUFs the way 0.40.21 did. The contract check returned 0; that check is not a quality bench.
- The Nex ctx32k repair. The Modelfile now has `qwen3.5` renderer and parser. No generation request was sent after that repair.

Design kept: Security casefile and risk-hunt stay on the oMLX Qwen4 hint; hunt reasoning stays on the gemma4 QAT hint and the same oMLX alias name; the router stays on the E4B ctx2k tag whose pin did not move. Design changed, in config already committed on this branch: Qwen3.8 Ollama fallbacks and the kat-coder fast-repair hint point at different files than the ones those seats were measured on. The Foundation-Sec arbiter tag was re-pulled with no before digest on record.
